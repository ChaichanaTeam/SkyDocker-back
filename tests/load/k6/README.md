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
