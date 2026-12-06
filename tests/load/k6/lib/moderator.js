import { check, sleep } from 'k6';
import { MODERATOR_PASSWORD, MODERATOR_REJECT_RATE, moderatorEmail } from './config.js';
import { expect, get, json, post } from './http.js';
import * as m from './metrics.js';

const REFRESH_AFTER_MS = 8 * 60 * 1000; // access token lives 10 min
const QUEUE_PAGE = 50;

function expiryDate() {
    const date = new Date();
    date.setUTCFullYear(date.getUTCFullYear() + 5);
    return date.toISOString().slice(0, 10);
}

class Moderator {
    constructor(number, rejectRate) {
        this.email = moderatorEmail(number);
        this.rejectRate = rejectRate;
        this.token = null;
        this.issuedAt = 0;
    }

    login() {
        const r = post('POST moderator/auth/login', 'moderator/auth/login', { email: this.email, password: MODERATOR_PASSWORD });
        if (!check(r, { 'moderator logged in': (res) => res.status === 200 && !!json(res, 'access_token') })) {
            console.error(`[moderator] ${this.email} cannot log in: ${r.status} ${r.body}`);
            return false;
        }
        this.token = r.json('access_token');
        this.issuedAt = Date.now();
        return true;
    }

    /** The refresh token is the httpOnly cookie, the VU cookie jar sends it back. */
    fresh() {
        if (Date.now() - this.issuedAt < REFRESH_AFTER_MS) return this.token;

        const r = post('POST moderator/auth/refresh', 'moderator/auth/refresh', undefined);
        if (r.status === 200 && json(r, 'access_token')) {
            this.token = r.json('access_token');
            this.issuedAt = Date.now();
        } else {
            this.login();
        }
        return this.token;
    }

    /** Free requests at the head of the queue, oldest first. */
    freeRequests() {
        const r = get('GET verification-requests/', 'verification-requests/', {
            token: this.fresh(), query: { status: 'pending', limit: QUEUE_PAGE, offset: 0 },
        });
        if (r.status === 401) {
            this.login();
            return [];
        }
        if (!check(r, { 'queue loaded': (res) => res.status === 200 })) return [];

        return (r.json() || []).filter((item) => item.review === null);
    }

    /** Opens the request (takes the review lock, gets the documents) and decides at once. */
    review(item) {
        const opened = get('GET verification-requests/{id}', `verification-requests/${item.id}`, {
            token: this.fresh(), expected: expect.okOr409,
        });
        if (opened.status === 409) {
            m.reviewLockConflicts.add(1);
            return;
        }
        // the queue page is a snapshot: another moderator may have decided it since
        if (opened.status === 200 && json(opened, 'status') !== 'pending') {
            m.alreadyDecided.add(1);
            return;
        }
        if (!check(opened, { 'request opened': (res) => res.status === 200 && (json(res, 'documents') || []).length > 0 })) return;

        const documents = opened.json('documents');
        if (Math.random() < this.rejectRate) {
            const r = post('POST verification-requests/{id}/reject', `verification-requests/${item.id}/reject`, {
                reason: 'Certificate scan is unreadable, please upload a clearer copy',
            }, { token: this.fresh(), expected: expect.okOr409 });
            if (check(r, { 'request rejected': (res) => res.status === 200 && json(res, 'status') === 'rejected' })) {
                m.moderatorDecisions.add(1, { decision: 'reject' });
                m.moderatorRejections.add(1);
            }
            return;
        }

        // one expiry date per privilege document, read from the certificate
        const expiry = {};
        for (const doc of documents) {
            if (doc.document_type.startsWith('privilege_')) expiry[doc.document_type.slice('privilege_'.length)] = expiryDate();
        }

        const r = post('POST verification-requests/{id}/approve', `verification-requests/${item.id}/approve`, {
            privilege_expiry: expiry,
        }, { token: this.fresh(), expected: expect.okOr409 });
        if (check(r, { 'request approved': (res) => res.status === 200 && json(res, 'request.status') === 'approved' })) {
            m.moderatorDecisions.add(1, { decision: 'approve' });
        }
    }
}

/** A moderator shift: log in, then take whatever the queue gives without a pause until the deadline. */
export function moderatorShift(number, deadlineMs, { rejectRate = MODERATOR_REJECT_RATE } = {}) {
    const moderator = new Moderator(number, rejectRate);
    if (!moderator.login()) return;

    const me = get('GET moderator/me', 'moderator/me', { token: moderator.token });
    check(me, { 'moderator profile loaded': (res) => res.status === 200 });

    while (Date.now() < deadlineMs) {
        const free = moderator.freeRequests();
        if (free.length === 0) {
            sleep(1);
            continue;
        }

        // a random one near the head, so moderators rarely reach for the same request
        moderator.review(free[Math.floor(Math.random() * Math.min(free.length, 20))]);
    }

    post('POST moderator/auth/logout', 'moderator/auth/logout', undefined);
}
