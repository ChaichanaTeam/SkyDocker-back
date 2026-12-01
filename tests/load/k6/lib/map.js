import { check, sleep } from 'k6';
import { CHECKIN_POINT, MAP_BOX_DEG, MAP_SESSION_SECONDS, scaled } from './config.js';
import { expect, get } from './http.js';
import { mapSessions } from './metrics.js';

function box(center) {
    const half = MAP_BOX_DEG / 2;
    return {
        country_tag: 'PL',
        min_lon: (center.lon - half).toFixed(5),
        min_lat: (center.lat - half).toFixed(5),
        max_lon: (center.lon + half).toFixed(5),
        max_lat: (center.lat + half).toFixed(5),
    };
}

/** One look at the map: the client loads live check-ins and zones of the visible box. */
export function loadMapView(token, center) {
    const query = box(center);

    const checkins = get('GET check-in/', 'check-in/', { token, query, group: 'map', expected: expect.okOr404 });
    const zones = get('GET geo-zone/', 'geo-zone/', {
        query: { ...query, height_m: 50 }, group: 'map', expected: expect.okOr404,
    });

    check(checkins, { 'map check-ins loaded': (r) => r.status === 200 || r.status === 404 });
    check(zones, { 'map zones loaded': (r) => r.status === 200 || r.status === 404 });
}

/**
 * About a minute of panning around the start point: a new box every 3-5 s,
 * like the client re-requesting after the map bounds change.
 */
export function mapSession(token, start, deadlineMs) {
    mapSessions.add(1);

    let center = { lon: start.lon, lat: start.lat };
    const until = Math.min(Date.now() + scaled(MAP_SESSION_SECONDS) * 1000, deadlineMs);

    while (Date.now() < until) {
        loadMapView(token, center);
        sleep(scaled(3 + Math.random() * 2));

        // pan, drifting back towards the flights so most boxes are not empty
        center = {
            lon: center.lon + (Math.random() - 0.5) * MAP_BOX_DEG + (CHECKIN_POINT.lon - center.lon) * 0.3,
            lat: center.lat + (Math.random() - 0.5) * MAP_BOX_DEG + (CHECKIN_POINT.lat - center.lat) * 0.3,
        };
    }
}
