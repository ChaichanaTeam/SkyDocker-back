// SkyDocker backend load test: self-registering pilots and seeded moderators.
// See README.md next to this file for the prerequisites and the knobs.
import exec from 'k6/execution';
import http from 'k6/http';
import { check, fail, sleep } from 'k6';
import {
    API, ARRIVAL_SECONDS, BASE_URL, DEMO, MODERATORS, MODERATORS_DURATION, MODERATOR_PASSWORD, PILOTS, REGISTER_ONLY, TIME_SCALE,
    moderatorEmail, newRunId, scaled,
} from './lib/config.js';
import { moderatorShift } from './lib/moderator.js';
import { COHORT, cohortOf, pilotJourney } from './lib/pilot.js';

// Moderators work until the last pilots have long passed verification and mostly landed
const MODERATOR_SECONDS = MODERATORS_DURATION
    ? parseInt(MODERATORS_DURATION, 10)
    : Math.ceil(ARRIVAL_SECONDS + Math.max(scaled(16 * 60), 180));
// Arrival + verification + 13 min late flight + slack
const PILOT_MAX_SECONDS = Math.ceil(ARRIVAL_SECONDS + Math.max(scaled(25 * 60), 300) + 300);
// The 80% cohort, exactly as cohortOf splits the indexes
const FLYERS = Array.from({ length: PILOTS }, (_, i) => cohortOf(i)).filter((c) => c === COHORT.FLY).length;

const thresholds = REGISTER_ONLY ? {
    http_req_failed: ['rate<0.01'],
    checks: ['rate>0.99'],
    http_req_duration: ['p(95)<500'],
    'http_req_duration{name:POST auth/register/request-otp}': ['p(95)<500'],
    'http_req_duration{name:POST auth/register/verify-otp}': ['p(95)<500'],
    'http_req_duration{name:POST auth/register}': ['p(95)<1000'],
    pilots_registered: [`count>=${PILOTS}`],
    flow_failures: ['count==0'],
} : {
    http_req_failed: ['rate<0.01'],
    checks: ['rate>0.99'],
    http_req_duration: ['p(95)<500'],
    'http_req_duration{group:map}': ['p(95)<300'],
    'http_req_duration{name:POST check-in/preview}': ['p(95)<1500'],
    'http_req_duration{name:POST verification-requests/}': ['p(95)<1000'],
    verification_wait_s: ['p(95)<30'],
    pilots_registered: [`count>=${PILOTS}`],
    checkins_started: [`count>=${FLYERS}`],
    flow_failures: ['count==0'],
};
if (!REGISTER_ONLY && TIME_SCALE === 1 && PILOTS >= 100) thresholds.checkins_ended_late = ['count>=1'];

const pilotsScenario = {
    executor: 'per-vu-iterations',
    exec: 'pilot',
    vus: PILOTS,
    iterations: 1,
    startTime: REGISTER_ONLY ? '0s' : '5s', // moderators are on shift first
    maxDuration: `${REGISTER_ONLY ? Math.ceil(ARRIVAL_SECONDS + 300) : PILOT_MAX_SECONDS}s`,
    gracefulStop: '60s',
};

export const options = {
    scenarios: REGISTER_ONLY ? { pilots: pilotsScenario } : {
        moderators: {
            executor: 'per-vu-iterations',
            exec: 'moderator',
            vus: MODERATORS,
            iterations: 1,
            maxDuration: `${MODERATOR_SECONDS + 60}s`,
            gracefulStop: '30s',
        },
        pilots: pilotsScenario,
    },
    thresholds,
    setupTimeout: '2m',
    summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

export function setup() {
    const runId = newRunId();
    const health = http.get(`${API}/health`);
    if (!check(health, { 'server is healthy': (r) => r.status === 200 })) fail(`${API}/health answered ${health.status}`);

    const demo = http.get(`${DEMO}/`);
    if (demo.status !== 200) fail('The demo API is off: run the server with DEBUG=1 (fixed OTP, demo catalog seed)');

    if (REGISTER_ONLY) {
        console.log(`run ${runId}: register only, ${PILOTS} pilots over ${ARRIVAL_SECONDS}s, ${BASE_URL}`);
        return { runId };
    }

    const seeded = http.post(`${DEMO}/drone-park/models/seed`);
    if (seeded.status !== 200) fail(`Drone model catalog seed failed: ${seeded.status} ${seeded.body}`);

    // every moderator of the shift must exist, see data/seed/moderators.loadtest.example.json
    const missing = [];
    for (let n = 1; n <= MODERATORS; n++) {
        const r = http.post(`${API}/moderator/auth/login`, JSON.stringify({ email: moderatorEmail(n), password: MODERATOR_PASSWORD }), {
            headers: { 'Content-Type': 'application/json' },
        });
        if (r.status !== 200) missing.push(moderatorEmail(n));
    }
    if (missing.length) fail(`Moderators cannot log in, seed them first: ${missing.join(', ')}`);

    console.log(`run ${runId}: ${PILOTS} pilots over ${ARRIVAL_SECONDS}s, ${MODERATORS} moderators for ${MODERATOR_SECONDS}s, ` +
        `time scale ${TIME_SCALE}, ${BASE_URL}`);
    return { runId };
}

export function moderator() {
    const number = exec.scenario.iterationInTest + 1;
    moderatorShift(number, Date.now() + MODERATOR_SECONDS * 1000);
}

export function pilot(data) {
    const index = exec.scenario.iterationInTest;
    // uniform arrival: pilot i comes i/PILOTS of the arrival window later
    sleep((index * ARRIVAL_SECONDS) / PILOTS);
    pilotJourney(index, data.runId);
}
