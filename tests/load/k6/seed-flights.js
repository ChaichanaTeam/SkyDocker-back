// Seed of the flights test: pilots flt_<SEED_ID>_<i> register, get A1 from the moderators and add a light drone.
// Safe to run again with the same SEED_ID: a pilot that exists logs in and only the missing steps run.
// See README.md, "Flights test".
import exec from 'k6/execution';
import http from 'k6/http';
import { check, fail, sleep } from 'k6';
import { API, MODERATORS, MODERATOR_PASSWORD, moderatorEmail } from './lib/config.js';
import { moderatorShift } from './lib/moderator.js';
import { Pilot } from './lib/pilot.js';
import { flowFailures, seedReady } from './lib/metrics.js';

const SEED_ID = __ENV.SEED_ID;
const SEED_PILOTS = parseInt(__ENV.SEED_PILOTS || '540', 10);
const ARRIVAL_SECONDS = parseFloat(__ENV.ARRIVAL_SECONDS || '120');
const REJECT_RATE = parseFloat(__ENV.SEED_REJECT_RATE || '0');
// moderators stay until the last pilots have their decision
const MODERATOR_SECONDS = Math.ceil(ARRIVAL_SECONDS + 240);

if (!SEED_ID) throw new Error('Set -e SEED_ID=<id>, the flights test logs in with the same id');

export const options = {
    scenarios: {
        moderators: {
            executor: 'per-vu-iterations', exec: 'moderator', vus: MODERATORS, iterations: 1,
            maxDuration: `${MODERATOR_SECONDS + 60}s`, gracefulStop: '30s',
        },
        pilots: {
            executor: 'per-vu-iterations', exec: 'pilot', vus: SEED_PILOTS, iterations: 1, startTime: '5s',
            maxDuration: `${MODERATOR_SECONDS + 60}s`, gracefulStop: '60s',
        },
    },
    thresholds: {
        seed_ready: [`count>=${SEED_PILOTS}`],
        flow_failures: ['count==0'],
        checks: ['rate>0.99'],
    },
    setupTimeout: '2m',
};

export function setup() {
    const health = http.get(`${API}/health`);
    if (health.status !== 200) fail(`${API}/health answered ${health.status}`);

    const missing = [];
    for (let n = 1; n <= MODERATORS; n++) {
        const r = http.post(`${API}/moderator/auth/login`, JSON.stringify({ email: moderatorEmail(n), password: MODERATOR_PASSWORD }), {
            headers: { 'Content-Type': 'application/json' },
        });
        if (r.status !== 200) missing.push(moderatorEmail(n));
    }
    if (missing.length) fail(`Moderators cannot log in, seed them first: ${missing.join(', ')}`);

    console.log(`seed ${SEED_ID}: ${SEED_PILOTS} pilots over ${ARRIVAL_SECONDS}s, ${MODERATORS} moderators`);
}

export function moderator() {
    moderatorShift(exec.scenario.iterationInTest + 1, Date.now() + MODERATOR_SECONDS * 1000, { rejectRate: REJECT_RATE });
}

export function pilot() {
    const index = exec.scenario.iterationInTest;
    sleep((index * ARRIVAL_SECONDS) / SEED_PILOTS);

    const p = new Pilot(index, SEED_ID, 'flt');
    if (!p.login() && !p.register()) return;
    if (!p.hasPrivilege('a1') && !p.getVerified()) return;
    if (!p.findDrone() && !p.addDrone({ lightest: true })) return;

    if (check(p, { 'pilot ready to fly': (x) => !!x.droneId })) seedReady.add(1);
    else flowFailures.add(1, { step: 'seed' });
}
