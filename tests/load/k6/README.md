# k6 load test

`skydocker.js` replays what pilots and moderators do in the app against a running backend.

## What it simulates

**Pilots** (500 by default) register themselves. They arrive at an even rate over 5 minutes and split into fixed cohorts by index:

| Cohort | Share | Journey |
|---|---|---|
| register only | 5% | register → profile, supported countries, privileges → leave |
| submit and leave | 15% | the same, then a verification request (operator number PDF + A1 PNG) → leave |
| fly | 80% | submit → poll own requests until decided → **resubmit when rejected** → A1 granted → add a catalog drone → check-in preview + start (A1, 50 m, 200 m, 10 min) → fly → end |

How a flight ends (also fixed by index):
- 20% end early, after 4–8 min (`ended_intime`).
- 60% end on time, after 9–9.8 min (`ended_intime`).
- 20% end late, after 11–13 min (`late_end`).

During the flight the pilot checks the active check-in once a minute. In ~10% of the minutes they open the map for ~60 s: every 3–5 s they pan to a new bbox, which loads `GET check-in/` and `GET geo-zone/`.

**Moderators** (20 by default) are seeded. They log in and take the queue head without pauses:
- open a free request, which takes the review lock and loads the documents;
- approve 90% (expiry +5 years for every `privilege_*` document) and reject 10% with a reason.

They refresh their token with the httpOnly cookie. Requests left pending by earlier runs get processed too.

## Prerequisites

1. `.env` has `DEBUG=1`. That gives a fixed `OTP_CODE`, a 999/min limit per route, and the demo API used to seed the drone catalog.
2. The backend is up (`docker compose up --build app worker`), with the PL border and geo-zones synced.
3. Seed the load-test moderators once. Either command works:
   ```bash
   docker compose exec worker python -m backend_src.worker seed moderators --file data/seed/moderators.loadtest.example.json
   # or from the host, with DB_HOST=localhost
   uv run python -m backend_src.worker seed moderators --file data/seed/moderators.loadtest.example.json
   ```

Rate limits are per client IP and route. In DEBUG one k6 machine stays under them: about 100 registrations per minute against a limit of 999.

## Run

```bash
# full run, about 25 min
k6 run tests/load/k6/skydocker.js

# k6 from Docker (Git Bash on Windows needs MSYS_NO_PATHCONV=1)
docker run --rm -v "$(pwd)/tests/load/k6:/scripts" grafana/k6 run \
  -e BASE_URL=http://host.docker.internal:8000 /scripts/skydocker.js

# smoke, about 1 min: all waits shrink 20x (the flight still ends ended_intime)
k6 run -e PILOTS=20 -e MODERATORS=2 -e ARRIVAL_SECONDS=20 -e TIME_SCALE=0.05 -e MODERATORS_DURATION=60 tests/load/k6/skydocker.js
```

| Variable | Default | Meaning |
|---|---|---|
| `BASE_URL` | `http://localhost:8000` | backend root |
| `MODE` | `full` | `register`: pilots only register (request-otp, verify-otp, register) and leave, no moderators |
| `PILOTS` | `500` | pilots, one VU each |
| `ARRIVAL_SECONDS` | `300` | window over which the pilots arrive evenly |
| `MODERATORS` | `20` | moderators, at most the number of seeded accounts |
| `MODERATOR_EMAIL_PATTERN` / `MODERATOR_PASSWORD` | `loadmod%02d@skydocker-load.me` / seed file | moderator accounts |
| `MODERATOR_REJECT_RATE` | `0.1` | share of rejected requests |
| `MODERATORS_DURATION` | arrival + 16 min | shift length, in seconds |
| `MAP_CHANCE` | `0.1` | chance per flight minute to open the map |
| `TIME_SCALE` | `1` | multiplier for every wait |
| `OTP_CODE` | `008967` | the DEBUG OTP from `.env` |
| `RUN_ID` | timestamp | goes into emails and serials, unique per run |

## Thresholds

- Overall: `http_req_failed < 1%`, `checks > 99%`, `p95 < 500 ms`.
- Map requests: `p95 < 300 ms`.
- Check-in preview: `p95 < 1.5 s`.
- Document upload: `p95 < 1 s`.
- Decision wait: `p95 < 30 s`.
- Every pilot registered, every flyer started a check-in, no broken flows (`flow_failures == 0`).

Empty map boxes (404) and review-lock collisions (409) count as expected answers.

Custom counters in the summary:
- `verification_*`: submitted, resubmitted, approved, rejected.
- `checkins_*`: started and ended early, on time, late.
- `map_sessions`, `moderator_decisions`, `review_lock_conflicts`.

# Flights test

`flights.js` checks only the flying phase: at least 500 check-ins live at once in Warszawa (45%), Poznań (35%) and Toruń (20%), while a quarter of the pilots keep looking at the map.

## 1. Seed the pilots

`seed-flights.js` prepares the pilots `flt_<SEED_ID>_<i>@skydocker-load.me` through the real path: register, send the verification request, get A1 from the seeded moderators (no rejections by default), add the lightest catalog drone. Run it again with the same `SEED_ID` and only the missing steps run.

| Variable | Default | Meaning |
|---|---|---|
| `SEED_ID` | required | id of the pilot set, the flights test takes the same one |
| `SEED_PILOTS` | `540` | pilots, 500 plus a margin |
| `ARRIVAL_SECONDS` | `120` | window over which they register |
| `MODERATORS` | `20` | moderators approving the requests |
| `SEED_REJECT_RATE` | `0` | share of rejected requests |

## 2. Fly

`setup()` searches take-off points: an 8 × 8 grid around each city goes through `POST check-in/preview` and only the passing points are kept. City centres lie in CTR/ATZ/RPA zones, so the flight is A1, 25 m high, 50 m range, with a drone under 250 g.

- Pilots log in and start their check-ins over `RAMP_SECONDS`, fly until the end of `HOLD_SECONDS` and land within one minute.
- Every pilot checks the active flight once a minute.
- Every 4th pilot is a viewer: each 3–5 s it loads `GET check-in/` and `GET geo-zone/` for a box, tagged `zoom` / `area`:
  - `local`, `own` — around the own flight (0.02–0.05°);
  - `city`, `own` — the own city (0.2°);
  - `city`, `other` — the two other cities;
  - `region`, `other` — Kraków, Gdańsk, Wrocław (0.3°);
  - `country`, `other` — all of Poland;
  - every 10th step also clicks a point (`GET geo-zone/point`).
- The `observer` scenario counts the live check-ins over all of Poland every 15 s (`active_checkins_seen`, minus the ones already live before the run).

| Variable | Default | Meaning |
|---|---|---|
| `SEED_ID` | required | the seed to fly with |
| `PILOTS` | `540` | pilots that fly |
| `RAMP_SECONDS` | `180` | window over which they take off |
| `HOLD_SECONDS` | `900` | how long all of them stay in the air |
| `VIEWER_SHARE` | `0.25` | share of pilots looking at the map |
| `POINT_GRID` | `8` | grid size of the take-off point search per city |

## Run inside the Docker network

Running k6 in the backend's `edge` network skips the Docker Desktop port forwarding (`host.docker.internal`), which drops connections under load.

```bash
K="docker run --rm --network skydocker-back_edge -v $(pwd)/tests/load/k6:/scripts -v $(pwd)/output/k6:/out grafana/k6 run -e BASE_URL=http://app:8000 -e SEED_ID=f1"
$K /scripts/seed-flights.js
$K --out csv=/out/flights.csv.gz /scripts/flights.js

# smoke, about 4 min in all
$K -e SEED_PILOTS=20 -e MODERATORS=2 -e ARRIVAL_SECONDS=10 /scripts/seed-flights.js
$K -e PILOTS=20 -e RAMP_SECONDS=20 -e HOLD_SECONDS=60 /scripts/flights.js
```

Thresholds:
- `active_checkins_seen` max ≥ 500 (92% of `PILOTS` for small runs).
- Every flight started and ended `ended_intime`, `flow_failures == 0`.
- Map `p95 < 300 ms`, overall and per `zoom`.
- Check-in: preview `p95 < 1.5 s`, start and end `p95 < 500 ms`, active-flight poll `p95 < 300 ms`.

`map_features` and `map_kb` show how many check-ins and how many kilobytes a box returns.

## Comparing versions (v1 vs v2)

Keep each run of `flights.js` in its own folder, `output/k6/flights/<version>/flights.csv.gz`, and chart one or several versions:

```bash
$K --out csv=/out/flights/v2/flights.csv.gz /scripts/flights.js
uv run --no-project --with matplotlib --with numpy python tests/load/k6/report/flights_charts.py \
  v1=output/k6/flights/v1 v2=output/k6/flights/v2 --out output/k6/flights/charts-v1-v2
```

It writes `1-live-checkins-and-p95.png`, `2-p95-per-request.png`, `3-map-traffic.png`, `4-headline.png` and `metrics.json`. A version keeps its colour in every chart. Compare runs made with the same `PILOTS`, `RAMP_SECONDS`, `HOLD_SECONDS` and `VIEWER_SHARE`, otherwise the load differs.

### The v2 map

`-e MAP_API=v2` makes the viewers behave like the v2 app. The zones are a package kept on the device:
- On the first map step, the viewer calls `GET v2 geo-zone/` without versions. Then it downloads the full geometry and activity packages from the storage by the presigned links (`GET package geometry` / `GET package activity`, group `package`).
- Once a minute, the viewer calls `GET v2 geo-zone/` with the versions it holds. It downloads only what the answer links (a `diff`, a `full` layer, or nothing).
- A pan loads only `GET check-in/` for the box, because the zones are already on the device.
- A tap (10% of the steps) calls `GET v2 geo-zone/{id}` for a zone of the package, in place of `geo-zone/point`.

The geo-zones must be published first (`python -m backend_src.worker run publish`). The k6 container must reach the storage address of the links (`STORAGE_PUBLIC_URL`).

Extra thresholds: `GET v2 geo-zone/` and `GET v2 geo-zone/{id}` `p95 < 300 ms`, package downloads `p95 < 2 s`.

### Update storm (v2)

This scenario reproduces the moment after a new geometry version is published. Every pilot syncs at once, viewers or not, and downloads the update from the storage. No real publish is needed: a client holding an older version from the history gets the same download.

| Variable | Default | Meaning |
|---|---|---|
| `STORM_AT` | off | seconds into the hold when the storm starts; needs `MAP_API=v2` |
| `STORM_SPREAD` | `60` | the pilots join one by one over this many seconds (60 = their minute polls; 10 = worst case) |
| `STORM_FROM` | empty | the geometry version the pilots hold: an id from the history gives a `diff`; empty gives the `full` package (worst case) |

Downloads of the storm are tagged `phase:storm` and must stay under `p95 < 5 s`. The flight calls keep their own thresholds, so a storm that slows down check-ins fails the run. Watch the storage while the storm runs: `docker stats skydocker_storage` (its limit is 1 GB).

```bash
$K -e MAP_API=v1 --out csv=/out/flights/v1/flights.csv.gz /scripts/flights.js
$K -e MAP_API=v2 --out csv=/out/flights/v2/flights.csv.gz /scripts/flights.js
$K -e MAP_API=v2 -e STORM_AT=300 -e STORM_SPREAD=10 --out csv=/out/flights/v2-storm/flights.csv.gz /scripts/flights.js
```
