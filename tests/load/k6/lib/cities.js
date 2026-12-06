// Cities of the flights test: where pilots take off and where the take-off points are searched
export const CITIES = {
    warszawa: { name: 'Warszawa', center: { lon: 21.012, lat: 52.23 }, search: { lon: 0.15, lat: 0.09 } },
    poznan: { name: 'Poznań', center: { lon: 16.925, lat: 52.406 }, search: { lon: 0.12, lat: 0.07 } },
    torun: { name: 'Toruń', center: { lon: 18.598, lat: 53.013 }, search: { lon: 0.08, lat: 0.05 } },
};
export const CITY_KEYS = Object.keys(CITIES);

// Places viewers look at besides the three cities
export const OTHER_REGIONS = [
    { name: 'Kraków', center: { lon: 19.945, lat: 50.065 } },
    { name: 'Gdańsk', center: { lon: 18.646, lat: 54.352 } },
    { name: 'Wrocław', center: { lon: 17.038, lat: 51.107 } },
];

/** Warszawa 45%, Poznań 35%, Toruń 20%, deterministic by the pilot index. */
export function cityOf(index) {
    const slot = index % 20;
    if (slot < 9) return 'warszawa';
    if (slot < 16) return 'poznan';
    return 'torun';
}

/** A grid of candidate take-off points over the search box of the city. */
export function candidates(key, steps) {
    const { center, search } = CITIES[key];
    const out = [];
    for (let i = 0; i < steps; i++) {
        for (let j = 0; j < steps; j++) {
            out.push({
                lon: +(center.lon - search.lon + (2 * search.lon * (i + 0.5)) / steps).toFixed(5),
                lat: +(center.lat - search.lat + (2 * search.lat * (j + 0.5)) / steps).toFixed(5),
            });
        }
    }
    return out;
}
