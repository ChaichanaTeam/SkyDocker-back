import http from 'k6/http';
import { API, API_V2 } from './config.js';

// Statuses that are a normal answer, not a failure: 404 for an empty map area, 409 for a review lock
const OK = http.expectedStatuses({ min: 200, max: 299 });
const OK_OR_404 = http.expectedStatuses({ min: 200, max: 299 }, 404);
const OK_OR_409 = http.expectedStatuses({ min: 200, max: 299 }, 409);

export const expect = { ok: OK, okOr404: OK_OR_404, okOr409: OK_OR_409 };

// `tags` adds custom tags (e.g. map zoom) to the request metrics
function params(name, { token, headers, group, expected, tags } = {}) {
    const all = { 'Content-Type': 'application/json', ...(headers || {}) };
    if (token) all.Authorization = `Bearer ${token}`;

    return {
        headers: all,
        tags: { ...(tags || {}), name, group: group || name.split(' ')[1].split('/')[0] },
        responseCallback: expected || OK,
    };
}

function url(path, query, base = API) {
    if (!query) return `${base}/${path}`;

    const qs = Object.entries(query)
        .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(value)}`)
        .join('&');
    return `${base}/${path}?${qs}`;
}

// `name` is "METHOD path-template", it groups the metrics of /x/{id} under one row
export function get(name, path, opts = {}) {
    return http.get(url(path, opts.query), params(name, opts));
}

export function getV2(name, path, opts = {}) {
    return http.get(url(path, opts.query, API_V2), params(name, opts));
}

/**
 * GET of an absolute link, e.g. a presigned storage link. The body is dropped (`responseType: 'none'`):
 * hundreds of VUs must not hold megabytes each, the transfer is still timed and counted.
 */
export function getUrl(name, link, opts = {}) {
    return http.get(link, { ...params(name, opts), responseType: 'none' });
}

export function post(name, path, body, opts = {}) {
    return http.post(url(path, opts.query), body === undefined ? null : JSON.stringify(body), params(name, opts));
}

export function patch(name, path, body, opts = {}) {
    return http.patch(url(path, opts.query), JSON.stringify(body), params(name, opts));
}

export function json(res, selector) {
    try {
        return selector === undefined ? res.json() : res.json(selector);
    } catch (_) {
        return undefined;
    }
}

/**
 * Multipart body with repeated fields, k6 objects can't repeat a key.
 * parts: [{ name, value }] or [{ name, filename, contentType, data: ArrayBuffer }]
 */
export function multipart(parts) {
    const boundary = `----k6skydocker${Math.random().toString(16).slice(2)}`;
    const chunks = [];

    for (const part of parts) {
        let head = `--${boundary}\r\nContent-Disposition: form-data; name="${part.name}"`;
        if (part.filename !== undefined) {
            head += `; filename="${part.filename}"\r\nContent-Type: ${part.contentType}\r\n\r\n`;
            chunks.push(bytes(head), new Uint8Array(part.data), bytes('\r\n'));
        } else {
            chunks.push(bytes(`${head}\r\n\r\n${part.value}\r\n`));
        }
    }
    chunks.push(bytes(`--${boundary}--\r\n`));

    const size = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
    const body = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) {
        body.set(chunk, offset);
        offset += chunk.length;
    }

    return { body: body.buffer, contentType: `multipart/form-data; boundary=${boundary}` };
}

export function postMultipart(name, path, parts, opts = {}) {
    const { body, contentType } = multipart(parts);
    const p = params(name, opts);
    p.headers['Content-Type'] = contentType;

    return http.post(url(path, opts.query), body, p);
}

function bytes(text) {
    // ASCII only: headers and form values of this test never carry other characters
    const out = new Uint8Array(text.length);
    for (let i = 0; i < text.length; i++) out[i] = text.charCodeAt(i) & 0xff;
    return out;
}
