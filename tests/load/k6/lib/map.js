import { check, sleep } from 'k6';
import { CHECKIN_POINT, MAP_BOX_DEG, MAP_SESSION_SECONDS, scaled } from './config.js';
import { expect, get, getUrl, getV2, json } from './http.js';
import { mapFeatures, mapKb, mapSessions, mapSteps, packageDownloads } from './metrics.js';

// Poland, the bbox the map shows fully zoomed out
export const POLAND = { min_lon: 14.1, min_lat: 49.0, max_lon: 24.2, max_lat: 54.9 };

function box(center, spanDeg) {
    const half = spanDeg / 2;
    return {
        country_tag: 'PL',
        min_lon: (center.lon - half).toFixed(5),
        min_lat: (center.lat - half).toFixed(5),
        max_lon: (center.lon + half).toFixed(5),
        max_lat: (center.lat + half).toFixed(5),
    };
}

/**
 * One look at the map: the client loads the live check-ins and the zones of the visible box.
 * `area` is a center and a span in degrees, or an explicit bbox; `tags` label the metrics (zoom, area).
 * Returns the number of check-ins in the box.
 */
export function viewBox(token, area, tags = {}) {
    const query = area.bbox ? { country_tag: 'PL', ...area.bbox } : box(area.center, area.span);
    const opts = { query, group: 'map', expected: expect.okOr404, tags };

    const checkins = get('GET check-in/', 'check-in/', { ...opts, token });
    const zones = get('GET geo-zone/', 'geo-zone/', { ...opts, query: { ...query, height_m: 50 } });
    mapSteps.add(1, tags);

    check(checkins, { 'map check-ins loaded': (r) => r.status === 200 || r.status === 404 });
    check(zones, { 'map zones loaded': (r) => r.status === 200 || r.status === 404 });

    const features = checkins.status === 200 ? (json(checkins, 'features') || []).length : 0;
    mapFeatures.add(features, tags);
    mapKb.add((checkins.body ? checkins.body.length : 0) / 1024, { ...tags, layer: 'check-ins' });
    mapKb.add((zones.body ? zones.body.length : 0) / 1024, { ...tags, layer: 'zones' });
    return features;
}

/** A click on the map: zones and ground elevation at one point. */
export function clickPoint(point, tags = {}) {
    const r = get('GET geo-zone/point', 'geo-zone/point', {
        query: { country_tag: 'PL', lon: point.lon.toFixed(5), lat: point.lat.toFixed(5), height_m: 50 },
        group: 'map', expected: expect.okOr404, tags,
    });
    check(r, { 'map point loaded': (res) => res.status === 200 || res.status === 404 });
}

/** One look of the full test, a box of MAP_BOX_DEG around the center. */
export function loadMapView(token, center) {
    viewBox(token, { center, span: MAP_BOX_DEG }, { zoom: 'city', area: 'own' });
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

/**
 * The v2 map of one device: the zones are a package kept on the phone. The client sends the versions it holds,
 * downloads what the answer links (full or diff) from the storage, and draws the zones without the server.
 */
export class MapV2 {
    constructor() {
        this.geometryStateId = null;
        this.activityStateId = null;
    }

    /** Brings both layers up to date; `holding` replaces the stored geometry version, e.g. an older one. */
    sync(tags = {}, holding = undefined) {
        const query = { country_tag: 'PL' };
        const geometry = holding === undefined ? this.geometryStateId : holding;
        if (geometry) query.geometry_state_id = geometry;
        if (this.activityStateId) query.activity_state_id = this.activityStateId;

        const r = getV2('GET v2 geo-zone/', 'geo-zone/', { query, group: 'map', tags });
        if (!check(r, { 'map versions loaded': (res) => res.status === 200 })) return false;

        const layers = { geometry: json(r, 'geometry'), activity: json(r, 'activity') };
        for (const [layer, link] of Object.entries(layers)) {
            if (link.url && !this.download(layer, link, tags)) return false;
        }
        this.geometryStateId = layers.geometry.state_id;
        this.activityStateId = layers.activity.state_id;
        return true;
    }

    download(layer, link, tags) {
        const all = { ...tags, layer, status: link.status };
        const r = getUrl(`GET package ${layer}`, link.url, { group: 'package', tags: all });
        packageDownloads.add(1, all);
        mapKb.add(parseInt(r.headers['Content-Length'] || '0', 10) / 1024, { ...tags, layer: 'zones', zoom: 'package' });

        return check(r, {
            'package downloaded': (res) => res.status === 200,
            'package is gzip-encoded': (res) => res.headers['Content-Encoding'] === 'gzip',
        });
    }

    /** A look at a box: the zones are on the device, only the live check-ins are loaded. */
    view(token, area, tags = {}) {
        const query = area.bbox ? { country_tag: 'PL', ...area.bbox } : box(area.center, area.span);
        const checkins = get('GET check-in/', 'check-in/', { query, token, group: 'map', expected: expect.okOr404, tags });
        mapSteps.add(1, tags);
        check(checkins, { 'map check-ins loaded': (r) => r.status === 200 || r.status === 404 });

        const features = checkins.status === 200 ? (json(checkins, 'features') || []).length : 0;
        mapFeatures.add(features, tags);
        mapKb.add((checkins.body ? checkins.body.length : 0) / 1024, { ...tags, layer: 'check-ins' });
        return features;
    }

    /** A tap on a zone: its texts, which the package leaves out. */
    tap(zoneId, tags = {}) {
        const r = getV2('GET v2 geo-zone/{id}', `geo-zone/${zoneId}`, { group: 'map', tags });
        check(r, { 'zone details loaded': (res) => res.status === 200 });
    }
}
