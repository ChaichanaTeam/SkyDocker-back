// Every knob of the run comes from `k6 run -e NAME=value`
const env = (name, fallback) => (__ENV[name] !== undefined && __ENV[name] !== '' ? __ENV[name] : fallback);

export const BASE_URL = env('BASE_URL', 'http://localhost:8000').replace(/\/+$/, '');
export const API = `${BASE_URL}/api/v1`;
export const API_V2 = `${BASE_URL}/api/v2`;

// v1: the map loads zones for every box from GET geo-zone/; v2: the zones are a package on the device,
// synced through GET v2 geo-zone/ and downloaded from the storage
export const MAP_API = env('MAP_API', 'v1');
if (MAP_API !== 'v1' && MAP_API !== 'v2') throw new Error(`MAP_API must be v1 or v2, not ${MAP_API}`);
export const DEMO = `${BASE_URL}/api/demo`;

// DEBUG=1 makes the OTP fixed, see OTP_CODE in .env
export const OTP_CODE = env('OTP_CODE', '008967');
export const PASSWORD = env('PILOT_PASSWORD', 'p455w0rd-load');

// full - every flow; register - pilots only register (request-otp, verify-otp, register) and leave, no moderators
export const MODE = env('MODE', 'full');
export const REGISTER_ONLY = MODE === 'register';

export const PILOTS = parseInt(env('PILOTS', '500'), 10);
export const ARRIVAL_SECONDS = parseFloat(env('ARRIVAL_SECONDS', '300'));

export const MODERATORS = parseInt(env('MODERATORS', '20'), 10);
// %02d is replaced by the moderator number, accounts from data/seed/moderators.loadtest.example.json
export const MODERATOR_EMAIL_PATTERN = env('MODERATOR_EMAIL_PATTERN', 'loadmod%02d@skydocker-load.me');
export const MODERATOR_PASSWORD = env('MODERATOR_PASSWORD', 'loadtest-moderator');
export const MODERATOR_REJECT_RATE = parseFloat(env('MODERATOR_REJECT_RATE', '0.1'));
export const MODERATORS_DURATION = env('MODERATORS_DURATION', '');

// Unique per run, emails and serials of earlier runs never collide.
// Init code runs in every VU, so the default is made once in setup() and handed to the VUs.
export function newRunId() {
    return env('RUN_ID', Date.now().toString(36));
}

// 1 is real time; 0.1 shrinks every wait for a quick smoke run (the flight itself stays 10 min on the server)
export const TIME_SCALE = parseFloat(env('TIME_SCALE', '1'));

// Check-in plan, the point passes for a1 / 50 m / 200 m (tests/constants.py CHECKIN_CLEAN_POINT)
export const CHECKIN_POINT = { lon: 17.0, lat: 53.5 };
export const CHECKIN_JITTER_DEG = parseFloat(env('CHECKIN_JITTER_DEG', '0.03'));
export const CHECKIN_MINUTES = 10;

// Map: chance per flight minute to open the map, how long a session lasts
export const MAP_CHANCE = parseFloat(env('MAP_CHANCE', '0.1'));
export const MAP_SESSION_SECONDS = 60;
export const MAP_BOX_DEG = 0.2;

// Cohorts out of 20 slots by pilot index: 1 slot = 5%
export const COHORT_REGISTER_ONLY_SLOTS = 1;   // 5%
export const COHORT_SUBMIT_AND_LEAVE_SLOTS = 3; // 15%, the remaining 80% fly

export function moderatorEmail(n) {
    return MODERATOR_EMAIL_PATTERN.replace('%02d', String(n).padStart(2, '0'));
}

export function scaled(seconds) {
    return seconds * TIME_SCALE;
}
