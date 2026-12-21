# Instructions for AI agents working in this repo

These rules were used while building the app with Claude Code. They hold for any agent (Claude Code, Codex, OpenCode).

## Run it (only Docker is needed)
| Goal | Command | Success looks like |
|---|---|---|
| Start and get the URL | `NO_BROWSER=1 ./start.sh` | prints `http://localhost:PORT` (picks a free port) |
| Prove everything works | `scripts/verify.sh` | last line `VERIFY OK`, exit code 0, about 1–3 minutes |
| Stop, keep data | `docker compose down` | |
| Stop, **delete all season data** | `docker compose down -v` | ask the user first |

`verify.sh` uses its own compose project and a random port, so it never touches a running season. If it fails, read the first failing step: steps are numbered 1/5 to 5/5.
Explain results to a non-technical user in their language and in plain words: say what was checked and what was not.

## Source of truth, in this order
0. `docs/constitution.md`: nine rules that no change may break.
1. `docs/spec.md`: requirements with IDs. Change behaviour only by changing the spec first.
2. `docs/arena/oracle.py`: the reference implementation of the rules. It is small and slow on purpose.
3. `docs/arena/scenarios/*.json`: 47 fixtures with expected results. **Never edit an `expected` value to make a test pass.** If a fixture is wrong, say so, explain why in `review_note`, and recompute it with the oracle.
4. `docs/architecture.md`: why each rule exists (decision records D1–D6).

## Code layout
- `app/core.py`: pure functions, no I/O, no clock, no randomness. All race logic lives here.
- `app/models.py`: input validation. `app/db.py`: SQL only. `app/main.py`: HTTP only.
- `simulator/sim.py`: must never import `app.core` rules for its truth. Its truth is physical (when a bird entered which loft). Otherwise `check.sh` would compare the app with itself.

## Workflow (spec-driven)
1. Add or change a requirement in `docs/spec.md` with an ID such as `CLK-6`.
2. Write a failing test whose name starts with the ID: `test_clk6_...`. `tests/test_traceability.py` fails while any ID has no test.
3. Implement in `app/core.py` (or the thin layer that owns it). If the rule changed, change `oracle.py` in the same commit.
4. Run the checks below. Commit in small steps with Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `build:`). Never squash.

## Checks
```bash
scripts/verify.sh
```
Fast loop while editing (stack running):
```bash
docker compose run --rm -v "$PWD:/srv" app pytest -q
```
CI (`.github/workflows/verify.yml`) runs `verify.sh` on amd64 and arm64.

`python3 scripts/trace.py` prints the requirement → test table.

## Hard rules
- Results are computed at query time from the whole event log. Do not add materialized results or caches without a spec change.
- `POST /events` answers 2xx for every valid event, including duplicates and conflicts. It answers 422 only for invalid input.
- `GET /races/{id}/results` returns a bare array, and speeds are written with exactly two decimals. Do not add fields.
- Never guess: unknown clock time, an unknown ring or a tied timer mapping means no result for that bird.
- Every simulator id starts with `SIM-`. Never use ids a real club or a reviewer might use.
- No secrets in git. The database password in `compose.yaml` is a local-only default.
- Docs are in Ukrainian; code, identifiers and commit messages are in English.
