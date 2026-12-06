import { check, sleep } from 'k6';
import encoding from 'k6/encoding';
import http from 'k6/http';
import {
    CHECKIN_JITTER_DEG, CHECKIN_MINUTES, CHECKIN_POINT, COHORT_REGISTER_ONLY_SLOTS, COHORT_SUBMIT_AND_LEAVE_SLOTS,
    MAP_CHANCE, OTP_CODE, PASSWORD, REGISTER_ONLY, TIME_SCALE, scaled,
} from './config.js';
import { expect, get, json, post, postMultipart } from './http.js';
import { mapSession } from './map.js';
import * as m from './metrics.js';

// Minimal files the upload accepts, types are detected by magic bytes
const PDF = encoding.b64decode(encoding.b64encode('%PDF-1.4 load test document'));
const PNG = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x20, 0x6c, 0x6f, 0x61, 0x64]).buffer;

const ACCESS_REFRESH_AFTER_MS = 12 * 60 * 1000; // access token lives 15 min
const http401Ok = http.expectedStatuses({ min: 200, max: 299 }, 401);
const MAX_SUBMISSIONS = 5;

export const COHORT = { REGISTER_ONLY: 'register_only', SUBMIT_AND_LEAVE: 'submit_and_leave', FLY: 'fly' };
export const ENDING = { EARLY: 'early', INTIME: 'intime', LATE: 'late' };

/** Deterministic split by the pilot index so the totals of a run are exact. */
export function cohortOf(index) {
    const slot = index % 20;
    if (slot < COHORT_REGISTER_ONLY_SLOTS) return COHORT.REGISTER_ONLY;
    if (slot < COHORT_REGISTER_ONLY_SLOTS + COHORT_SUBMIT_AND_LEAVE_SLOTS) return COHORT.SUBMIT_AND_LEAVE;
    return COHORT.FLY;
}

/** 20% early, 60% on time, 20% late; independent from the cohort slot. */
export function endingOf(index) {
    const slot = Math.floor(index / 20) % 5;
    if (slot === 0) return ENDING.EARLY;
    if (slot === 1) return ENDING.LATE;
    return ENDING.INTIME;
}

function between(min, max) {
    return min + Math.random() * (max - min);
}

function digits(n) {
    let out = '';
    for (let i = 0; i < n; i++) out += Math.floor(Math.random() * 10);
    return out;
}

function fail(step, res) {
    m.flowFailures.add(1, { step });
    console.warn(`[pilot] ${step} failed: ${res ? `${res.status} ${String(res.body).slice(0, 300)}` : 'no response'}`);
    return false;
}

export class Pilot {
    // `prefix` keeps the accounts of different tests apart: lt_ for the full test, flt_ for the flights test
    constructor(index, runId, prefix = 'lt') {
        this.index = index;
        this.runId = runId;
        this.prefix = prefix;
        this.email = `${prefix}_${runId}_${index}@skydocker-load.me`;
        this.phone = `+4850${digits(7)}`;
        this.pilotNumber = `POL-${prefix}-${runId}-${index}`.toUpperCase();
        this.token = null;
        this.refreshToken = null;
        this.issuedAt = 0;
    }

    setTokens(body) {
        this.token = body.access_token;
        this.refreshToken = body.refresh_token;
        this.issuedAt = Date.now();
    }

    /** Rotates the session before the access token runs out, like the client does. */
    fresh() {
        if (Date.now() - this.issuedAt < ACCESS_REFRESH_AFTER_MS) return this.token;

        const r = post('POST auth/refresh', 'auth/refresh', { refresh_token: this.refreshToken });
        if (check(r, { 'token refreshed': (res) => res.status === 200 && !!json(res, 'access_token') })) {
            this.setTokens(r.json());
        } else {
            // the refresh token is single use, a lost answer is fixed by logging in again
            const login = post('POST auth/login', 'auth/login', { email: this.email, password: PASSWORD });
            if (login.status === 200) this.setTokens(login.json());
        }
        return this.token;
    }

    /** true when the account exists and the password fits; 401 is an expected answer here. */
    login() {
        const r = post('POST auth/login', 'auth/login', { email: this.email, password: PASSWORD }, {
            expected: http401Ok,
        });
        if (r.status !== 200 || !json(r, 'access_token')) return false;

        this.setTokens(r.json());
        return true;
    }

    hasPrivilege(privilege) {
        const r = get('GET pilots/me/privileges', 'pilots/me/privileges', { token: this.fresh() });
        return r.status === 200 && (r.json() || []).some((p) => p.flying_privilege === privilege);
    }

    /** The first own drone, its id is kept for the check-in. */
    findDrone() {
        const r = get('GET pilots/me/drones', 'pilots/me/drones', { token: this.fresh() });
        const drones = r.status === 200 ? r.json() || [] : [];
        if (drones.length === 0) return false;

        this.droneId = drones[0].id;
        return true;
    }

    register() {
        let r = post('POST auth/register/request-otp', 'auth/register/request-otp', { email: this.email });
        if (!check(r, { 'otp requested': (res) => res.status === 200 && !!json(res, 'token') })) return fail('request-otp', r);
        const verifyToken = r.json('token');

        r = post('POST auth/register/verify-otp', 'auth/register/verify-otp', { code: OTP_CODE }, { token: verifyToken });
        if (!check(r, { 'otp verified': (res) => res.status === 200 && !!json(res, 'token') })) return fail('verify-otp', r);
        const registerToken = r.json('token');

        r = post('POST auth/register', 'auth/register', { password: PASSWORD }, { token: registerToken });
        if (!check(r, { 'registered': (res) => res.status === 200 && !!json(res, 'access_token') })) return fail('register', r);

        this.setTokens(r.json());
        m.pilotsRegistered.add(1);
        return true;
    }

    lookAround() {
        const me = get('GET pilots/me', 'pilots/me', { token: this.fresh() });
        check(me, { 'profile loaded': (res) => res.status === 200 && json(res, 'email') !== undefined });

        const countries = get('GET geo-zone/country/supported', 'geo-zone/country/supported', { token: this.fresh() });
        check(countries, { 'countries loaded': (res) => res.status === 200 });

        const privileges = get('GET pilots/me/privileges', 'pilots/me/privileges', { token: this.fresh() });
        check(privileges, { 'privileges loaded': (res) => res.status === 200 });
    }

    /** Preview, then upload the operator registration and the A1 certificate; the id of the new request. */
    submitVerification() {
        const documentTypes = ['operator_number', 'privilege_a1'];
        let r = post('POST verification-requests/preview', 'verification-requests/preview', {
            first_name: 'Load',
            last_name: `Pilot${this.index}`,
            phone_number: this.phone,
            pilot_number: this.pilotNumber,
            keep_documents: false,
            document_types: documentTypes,
        }, { token: this.fresh() });
        if (!check(r, { 'verification previewed': (res) => res.status === 200 && !!json(res, 'verification_token') })) {
            return fail('verification-preview', r) || null;
        }

        r = postMultipart('POST verification-requests/', 'verification-requests/', [
            { name: 'document_types', value: documentTypes[0] },
            { name: 'document_types', value: documentTypes[1] },
            { name: 'files', filename: 'operator.pdf', contentType: 'application/pdf', data: PDF },
            { name: 'files', filename: 'a1.png', contentType: 'image/png', data: PNG },
        ], { token: this.fresh(), headers: { 'X-Verification-Token': r.json('verification_token') } });
        // a fast moderator can decide before the answer is read back, so any status of the new request is fine
        if (!check(r, { 'verification submitted': (res) => res.status === 201 && !!json(res, 'id') })) {
            return fail('verification-upload', r) || null;
        }

        m.verificationSubmitted.add(1);
        return r.json('id');
    }

    /** Polls the own requests every ~5 s until a moderator decides: "approved", "rejected" or null on timeout. */
    awaitDecision(requestId) {
        const startedAt = Date.now();
        const deadline = startedAt + Math.max(scaled(15 * 60), 120) * 1000;

        while (Date.now() < deadline) {
            sleep(scaled(5));
            const r = get('GET pilots/me/verification-requests', 'pilots/me/verification-requests', { token: this.fresh() });
            if (r.status !== 200) continue;

            const own = (r.json() || []).find((item) => item.id === requestId);
            if (own && own.status !== 'pending') {
                m.verificationWait.add((Date.now() - startedAt) / 1000);
                if (own.status === 'rejected') {
                    check(own, { 'rejection has a reason': (item) => !!item.reason });
                }
                return own.status;
            }
        }

        fail('verification-timeout', null);
        return null;
    }

    /** Submits until approved, a rejected request is sent again as a new one. */
    getVerified() {
        for (let attempt = 0; attempt < MAX_SUBMISSIONS; attempt++) {
            const id = this.submitVerification();
            if (id === null || id === undefined) return false;
            if (attempt > 0) m.verificationResubmitted.add(1);

            const decision = this.awaitDecision(id);
            if (decision === 'approved') {
                m.verificationApprovedSeen.add(1);
                const r = get('GET pilots/me/privileges', 'pilots/me/privileges', { token: this.fresh() });
                return check(r, {
                    'a1 granted': (res) => res.status === 200 && (res.json() || []).some((p) => p.flying_privilege === 'a1'),
                });
            }
            if (decision !== 'rejected') return false;

            m.verificationRejectedSeen.add(1);
            sleep(scaled(between(5, 15))); // reads the reason, fixes the scan
        }

        return fail('verification-attempts', null);
    }

    /** `lightest`: the lightest catalog model, it flies lowest-limit zones (CTR, ATZ) in cities. */
    addDrone({ lightest = false } = {}) {
        const r = get('GET drone-models/', 'drone-models/', { token: this.fresh() });
        if (!check(r, { 'catalog loaded': (res) => res.status === 200 && (res.json() || []).length > 0 })) return fail('catalog', r);

        // a light model fits the A1 subcategory without zone mass limits
        const models = r.json().filter((model) => model.mtom < 900).sort((a, b) => a.mtom - b.mtom);
        if (models.length === 0) return fail('catalog-light-model', r);
        const model = lightest ? models[0] : models[Math.floor(Math.random() * Math.min(models.length, 5))];

        const created = post('POST pilots/me/drones', 'pilots/me/drones', {
            model_id: model.id,
            serial_number: `${this.prefix}-${this.runId}-${this.index}-${digits(4)}`.toUpperCase(),
            category: model.mtom < 250 ? 'c0' : 'c1',
        }, { token: this.fresh() });
        if (!check(created, { 'drone added': (res) => res.status === 201 && !!json(res, 'id') })) return fail('add-drone', created);

        this.droneId = created.json('id');
        get('GET pilots/me/drones', 'pilots/me/drones', { token: this.fresh() });
        return true;
    }

    /** `plan` overrides height, range and duration of the default A1 flight. */
    preview(point, plan = {}, expected = expect.ok) {
        return post('POST check-in/preview', 'check-in/preview', {
            country_tag: 'PL',
            home_point: point,
            drone_id: this.droneId,
            category: 'a1',
            height: 50,
            range: 200,
            duration: CHECKIN_MINUTES,
            ...plan,
        }, { token: this.fresh(), expected });
    }

    startCheckin() {
        const startedAt = Date.now();
        this.point = {
            lon: +(CHECKIN_POINT.lon + between(-CHECKIN_JITTER_DEG, CHECKIN_JITTER_DEG)).toFixed(5),
            lat: +(CHECKIN_POINT.lat + between(-CHECKIN_JITTER_DEG, CHECKIN_JITTER_DEG)).toFixed(5),
        };

        let r = this.preview(this.point);
        if (r.status === 422 || r.status === 502) {
            // a zone near the jittered point or the elevation lookup: the known clean point, once
            this.point = { ...CHECKIN_POINT };
            r = this.preview(this.point);
        }
        if (!check(r, { 'check-in previewed': (res) => res.status === 200 && !!json(res, 'checkin_token') })) {
            return fail('checkin-preview', r);
        }

        // the token lives 60 s, the client starts right away
        r = post('POST check-in/', 'check-in/', { checkin_token: r.json('checkin_token') }, { token: this.fresh() });
        if (!check(r, { 'check-in started': (res) => res.status === 201 && json(res, 'properties.status') === 'created' })) {
            return fail('checkin-create', r);
        }

        m.checkinStart.add(Date.now() - startedAt);
        m.checkinsStarted.add(1);
        this.flightStartedAt = Date.now();
        return true;
    }

    /** The flight: a status check every minute, and in ~10% of the minutes a look at the map. */
    fly(ending) {
        const minutes = {
            [ENDING.EARLY]: between(4, 8),
            [ENDING.INTIME]: between(9, 9.8),
            [ENDING.LATE]: between(11, 13),
        }[ending];
        const endAt = this.flightStartedAt + scaled(minutes * 60) * 1000;

        while (Date.now() < endAt) {
            const tickEnd = Math.min(Date.now() + scaled(60) * 1000, endAt);

            const active = get('GET pilots/me/check-ins/active', 'pilots/me/check-ins/active', { token: this.fresh() });
            check(active, { 'flight is active': (res) => res.status === 200 });

            if (Math.random() < MAP_CHANCE) mapSession(this.fresh(), this.point, tickEnd);

            const left = (tickEnd - Date.now()) / 1000;
            if (left > 0) sleep(left);
        }
    }

    endCheckin(ending) {
        const r = post('POST check-in/end', 'check-in/end', undefined, { token: this.fresh() });
        if (!check(r, { 'check-in ended': (res) => res.status === 200 })) return fail('checkin-end', r);

        const status = json(r, 'properties.status');
        if (TIME_SCALE === 1) {
            const expected = ending === ENDING.LATE ? 'late_end' : 'ended_intime';
            check(status, { [`ended as ${expected}`]: (s) => s === expected });
        }

        if (status === 'late_end') m.checkinsEndedLate.add(1);
        else if (ending === ENDING.EARLY) m.checkinsEndedEarly.add(1);
        else m.checkinsEndedIntime.add(1);

        const history = get('GET pilots/me/check-ins', 'pilots/me/check-ins', { token: this.fresh(), query: { limit: 10 } });
        check(history, { 'history loaded': (res) => res.status === 200 });
        get('GET pilots/me', 'pilots/me', { token: this.fresh() });
        return true;
    }
}

export function pilotJourney(index, runId) {
    const pilot = new Pilot(index, runId);
    const cohort = cohortOf(index);

    if (!pilot.register()) return;
    if (REGISTER_ONLY) return;
    sleep(scaled(between(1, 3)));
    pilot.lookAround();

    if (cohort === COHORT.REGISTER_ONLY) {
        m.pilotsLeftAfterRegister.add(1);
        return;
    }

    sleep(scaled(between(5, 20))); // fills the form, scans documents
    if (cohort === COHORT.SUBMIT_AND_LEAVE) {
        if (pilot.submitVerification() !== null) m.pilotsLeftAfterSubmit.add(1);
        return;
    }

    if (!pilot.getVerified()) return;
    sleep(scaled(between(3, 10)));
    if (!pilot.addDrone()) return;
    sleep(scaled(between(5, 20))); // goes to the take-off point
    if (!pilot.startCheckin()) return;

    const ending = endingOf(index);
    pilot.fly(ending);
    pilot.endCheckin(ending);
}
