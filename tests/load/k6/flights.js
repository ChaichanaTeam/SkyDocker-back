// Flights test: >=500 pilots fly at once in Warszawa, Poznań and Toruń; a quarter of them keep looking at the map,
// around their own flight and in other regions. Pilots come from seed-flights.js with the same SEED_ID.
// See README.md, "Flights test".
import exec from 'k6/execution';
import http from 'k6/http';
import { check, fail, sleep } from 'k6';
import { API, API_V2, MAP_API } from './lib/config.js';
import { CITIES, CITY_KEYS, OTHER_REGIONS, candidates, cityOf } from './lib/cities.js';
import { expect, get, json, post } from './lib/http.js';
import { MapV2, POLAND, clickPoint, viewBox } from './lib/map.js';
import * as m from './lib/metrics.js';
import { Pilot } from './lib/pilot.js';

const SEED_ID = __ENV.SEED_ID;
const PILOTS = parseInt(__ENV.PILOTS || '540', 10);
const RAMP_SECONDS = parseFloat(__ENV.RAMP_SECONDS || '180');
const HOLD_SECONDS = parseFloat(__ENV.HOLD_SECONDS || '900');
const VIEWER_EVERY = Math.max(1, Math.round(1 / parseFloat(__ENV.VIEWER_SHARE || '0.25'))); // every 4th pilot
const GRID = parseInt(__ENV.POINT_GRID || '8', 10); // GRID x GRID candidate take-off points per city
const MIN_POINTS = 10;
const TARGET_ACTIVE = Math.min(500, Math.floor(PILOTS * 0.92));
const V2 = MAP_API === 'v2';
const SYNC_SECONDS = 60; // a v2 map checks its versions once a minute

// Update storm (v2): STORM_AT seconds into the hold every pilot syncs within STORM_SPREAD seconds, holding the
// geometry STORM_FROM (diff) or nothing (full), as after a new version was published
const STORM_AT = __ENV.STORM_AT ? parseFloat(__ENV.STORM_AT) : null;
const STORM_SPREAD = parseFloat(__ENV.STORM_SPREAD || '60');
const STORM_FROM = __ENV.STORM_FROM || null;

if (!SEED_ID) throw new Error('Set -e SEED_ID=<id> of a seed-flights.js run');
if (STORM_AT !== null && !V2) throw new Error('STORM_AT needs MAP_API=v2');

// Low and short, so the flight fits under the free limit of city CTR/ATZ zones with a light drone
const PLAN = { height: 25, range: 50, duration: Math.min(180, Math.ceil((RAMP_SECONDS + HOLD_SECONDS) / 60) + 5) };
const PREVIEW_TRY = http.expectedStatuses({ min: 200, max: 299 }, 404, 422, 502);
const RUN_SECONDS = Math.ceil(RAMP_SECONDS + HOLD_SECONDS + 150);

export const options = {
    scenarios: {
        flights: {
            executor: 'per-vu-iterations', exec: 'flight', vus: PILOTS, iterations: 1,
            maxDuration: `${RUN_SECONDS}s`, gracefulStop: '60s',
        },
        observer: {
            executor: 'per-vu-iterations', exec: 'observe', vus: 1, iterations: 1,
            maxDuration: `${RUN_SECONDS}s`, gracefulStop: '30s',
        },
    },
    thresholds: {
        active_checkins_seen: [`max>=${TARGET_ACTIVE}`],
        checkins_started: [`count>=${TARGET_ACTIVE}`],
        checkins_ended_intime: [`count>=${TARGET_ACTIVE}`],
        flow_failures: ['count==0'],
        http_req_failed: ['rate<0.01'],
        checks: ['rate>0.99'],
        'http_req_duration{group:map}': ['p(95)<300'],
        'http_req_duration{group:map,zoom:local}': ['p(95)<300'],
        'http_req_duration{group:map,zoom:city}': ['p(95)<300'],
        'http_req_duration{group:map,zoom:region}': ['p(95)<300'],
        'http_req_duration{group:map,zoom:country}': ['p(95)<300'],
        'http_req_duration{name:POST check-in/preview}': ['p(95)<1500'],
        'http_req_duration{name:POST check-in/}': ['p(95)<500'],
        'http_req_duration{name:POST check-in/end}': ['p(95)<500'],
        'http_req_duration{name:GET pilots/me/check-ins/active}': ['p(95)<300'],
        ...(V2 ? {
            'http_req_duration{name:GET v2 geo-zone/}': ['p(95)<300'],
            'http_req_duration{name:GET v2 geo-zone/{id}}': ['p(95)<300'],
            'http_req_duration{group:package,phase:normal}': ['p(95)<2000'],
        } : {}),
        ...(STORM_AT !== null ? { 'http_req_duration{group:package,phase:storm}': ['p(95)<5000'] } : {}),
    },
    setupTimeout: '5m',
    summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

function between(min, max) {
    return min + Math.random() * (max - min);
}

function endOwnCheckin(pilot) {
    return post('POST check-in/end', 'check-in/end', undefined, { token: pilot.fresh(), expected: expect.okOr404 });
}

function flightFailed(step, res) {
    m.flowFailures.add(1, { step });
    console.warn(`[flight] ${step} failed: ${res ? `${res.status} ${String(res.body).slice(0, 200)}` : 'no response'}`);
}

/** Finds take-off points that pass the check-in rules in each city, with the probe pilot's drone. */
export function setup() {
    const health = http.get(`${API}/health`);
    if (health.status !== 200) fail(`${API}/health answered ${health.status}`);

    const probe = new Pilot(0, SEED_ID, 'flt');
    if (!probe.login() || !probe.findDrone()) fail(`Pilot ${probe.email} is not seeded, run seed-flights.js with SEED_ID=${SEED_ID}`);
    endOwnCheckin(probe);

    const points = {};
    for (const key of CITY_KEYS) {
        points[key] = candidates(key, GRID).filter((point) => probe.preview(point, PLAN, PREVIEW_TRY).status === 200);
        console.log(`${CITIES[key].name}: ${points[key].length} of ${GRID * GRID} take-off points pass`);
        if (points[key].length < MIN_POINTS) fail(`Only ${points[key].length} take-off points pass in ${CITIES[key].name}`);
    }

    // check-ins left by other runs are on the map too; the observer counts only what this run adds
    const baseline = countLive(probe);
    console.log(`check-ins already live before the run: ${baseline}`);

    const zoneIds = V2 ? packageZoneIds() : [];
    const endAt = Date.now() + (RAMP_SECONDS + HOLD_SECONDS) * 1000;
    const stormAt = STORM_AT !== null ? endAt - (HOLD_SECONDS - STORM_AT) * 1000 : null;
    console.log(`flights ${SEED_ID}: ${PILOTS} pilots, ramp ${RAMP_SECONDS}s, hold ${HOLD_SECONDS}s, map ${MAP_API}, plan ${JSON.stringify(PLAN)}`);
    if (stormAt) console.log(`update storm ${STORM_AT}s into the hold, over ${STORM_SPREAD}s, from ${STORM_FROM || 'nothing (full)'}`);
    return { points, endAt, baseline, zoneIds, stormAt };
}

/** Ids of the zones of the current geometry package, the zones a v2 viewer can tap. */
function packageZoneIds() {
    const state = http.get(`${API_V2}/geo-zone/?country_tag=PL`);
    if (state.status !== 200) fail(`GET v2 geo-zone/ answered ${state.status}, publish the geo-zones first`);

    const geometry = http.get(state.json('geometry.url'));
    if (geometry.status !== 200) fail(`The geometry package answered ${geometry.status}`);
    const ids = geometry.json('features.#.properties.id');
    console.log(`geometry ${state.json('geometry.state_id').slice(0, 12)}: ${ids.length} zones`);
    return ids;
}

/** Preview + start; the jittered point first, then other passing points of the city. */
function startFlight(pilot, city, points) {
    const startedAt = Date.now();
    const base = points[pilot.index % points.length];
    const tries = [
        { lon: +(base.lon + between(-0.0005, 0.0005)).toFixed(5), lat: +(base.lat + between(-0.0005, 0.0005)).toFixed(5) },
        base,
        points[(pilot.index + 1) % points.length],
        points[(pilot.index + 7) % points.length],
    ];

    for (const point of tries) {
        const preview = pilot.preview(point, PLAN, PREVIEW_TRY);
        if (preview.status !== 200) continue;

        const r = post('POST check-in/', 'check-in/', { checkin_token: preview.json('checkin_token') }, { token: pilot.fresh() });
        if (!check(r, { 'check-in started': (res) => res.status === 201 && json(res, 'properties.status') === 'created' })) {
            flightFailed('checkin-create', r);
            return null;
        }
        m.checkinStart.add(Date.now() - startedAt, { city });
        m.checkinsStarted.add(1, { city });
        return point;
    }

    flightFailed('checkin-preview', null);
    return null;
}

/** One map step of a viewer: 60% own places, 40% other regions, sometimes a click on a point or a zone. */
function viewerStep(pilot, city, own, map, zoneIds) {
    const r = Math.random();
    let area;
    let tags;
    if (r < 0.3) {
        area = { center: own, span: between(0.02, 0.05) };
        tags = { zoom: 'local', area: 'own' };
    } else if (r < 0.6) {
        const c = CITIES[city].center;
        area = { center: { lon: c.lon + between(-0.05, 0.05), lat: c.lat + between(-0.03, 0.03) }, span: 0.2 };
        tags = { zoom: 'city', area: 'own' };
    } else if (r < 0.75) {
        const others = CITY_KEYS.filter((k) => k !== city);
        area = { center: CITIES[others[Math.floor(Math.random() * others.length)]].center, span: 0.2 };
        tags = { zoom: 'city', area: 'other' };
    } else if (r < 0.9) {
        area = { center: OTHER_REGIONS[Math.floor(Math.random() * OTHER_REGIONS.length)].center, span: 0.3 };
        tags = { zoom: 'region', area: 'other' };
    } else {
        area = { bbox: POLAND };
        tags = { zoom: 'country', area: 'other' };
    }

    if (map) {
        map.view(pilot.fresh(), area, tags);
        if (Math.random() < 0.1) map.tap(zoneIds[Math.floor(Math.random() * zoneIds.length)], tags);
        return;
    }

    viewBox(pilot.fresh(), area, tags);
    if (Math.random() < 0.1) {
        const c = area.center || own;
        clickPoint({ lon: c.lon + between(-0.01, 0.01), lat: c.lat + between(-0.01, 0.01) }, tags);
    }
}

export function flight(data) {
    const index = exec.scenario.iterationInTest;
    sleep((index * RAMP_SECONDS) / PILOTS);

    const pilot = new Pilot(index, SEED_ID, 'flt');
    if (!pilot.login()) return flightFailed('login', null);
    if (!pilot.findDrone()) return flightFailed('no-drone', null);
    endOwnCheckin(pilot); // a leftover of an interrupted run

    const city = cityOf(index);
    const own = startFlight(pilot, city, data.points[city]);
    if (!own) return;

    const viewer = index % VIEWER_EVERY === VIEWER_EVERY - 1;
    const map = V2 ? new MapV2() : null;
    // pilots join the storm one after another over STORM_SPREAD, like phones whose minute polls fall apart
    let stormAt = data.stormAt ? data.stormAt + (index / PILOTS) * STORM_SPREAD * 1000 : null;
    let nextStatusAt = 0;
    let nextSyncAt = 0;
    while (Date.now() < data.endAt) {
        if (Date.now() >= nextStatusAt) {
            const active = get('GET pilots/me/check-ins/active', 'pilots/me/check-ins/active', { token: pilot.fresh() });
            check(active, { 'flight is active': (res) => res.status === 200 });
            nextStatusAt = Date.now() + 60 * 1000;
        }

        if (stormAt && Date.now() >= stormAt) {
            if (!map.sync({ phase: 'storm' }, STORM_FROM)) flightFailed('storm-sync', null);
            stormAt = null;
            nextSyncAt = Date.now() + SYNC_SECONDS * 1000;
        }

        if (viewer) {
            if (map && Date.now() >= nextSyncAt) {
                if (!map.sync({ phase: 'normal' })) flightFailed('map-sync', null);
                nextSyncAt = Date.now() + SYNC_SECONDS * 1000;
            }
            viewerStep(pilot, city, own, map, data.zoneIds);
            sleep(between(3, 5));
        } else {
            const wakeAt = Math.min(nextStatusAt, data.endAt, stormAt || Infinity);
            sleep(Math.max(0, wakeAt - Date.now()) / 1000);
        }
    }

    sleep(between(0, 60)); // pilots land within a minute of each other
    const r = endOwnCheckin(pilot);
    if (check(r, { 'flight ended in time': (res) => res.status === 200 && json(res, 'properties.status') === 'ended_intime' })) {
        m.checkinsEndedIntime.add(1, { city });
    } else {
        flightFailed('checkin-end', r);
    }
}

function countLive(pilot) {
    const r = get('GET check-in/', 'check-in/', {
        token: pilot.fresh(), query: { country_tag: 'PL', ...POLAND }, group: 'observer', expected: expect.okOr404,
    });
    return r.status === 200 ? (json(r, 'features') || []).length : 0;
}

/** Counts the live check-ins of this run over all of Poland every 15 s: the proof of how many fly at once. */
export function observe(data) {
    const pilot = new Pilot(0, SEED_ID, 'flt');
    if (!pilot.login()) return flightFailed('observer-login', null);

    while (Date.now() < data.endAt + 90 * 1000) {
        m.activeCheckinsSeen.add(Math.max(0, countLive(pilot) - data.baseline));
        sleep(15);
    }
}
