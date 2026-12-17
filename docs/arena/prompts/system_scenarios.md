You are a senior backend engineer reviewing the design of a small service. Answer from reasoning only; you have no tools except final_answer.

## The service
A homing-pigeon club runs races all season. Birds are driven to a release point and released together. Each bird flies home to its own loft. The distance from the release point to every loft is known. Flight time runs from release to the bird's FIRST entry into its loft after release. The winner has the highest speed = distance / flight time.

Every loft has an electronic timer. It records every bird entry and sends events. The service ingests events and serves race results.

## Protocol
POST /events, one JSON event per request. A 2xx reply means the event is accepted.

| type | sent by | fields |
|---|---|---|
| race | club, before the start | race_id, release_at, entries (list of {ring, loft_id}), distances_m (object loft_id -> metres) |
| arrival | timer | timer_id, seq, race_id, ring, clock |
| power_on | timer, after a power cut | timer_id, seq, clock |
| clock_check | timer, when a judge checks the clock | timer_id, seq, clock, true_time |
| ring_replaced | bird owner | old_ring, new_ring |

Facts:
- Times are ISO 8601 UTC, e.g. 2026-06-01T07:12:30Z. `clock` is the time on the timer's clock.
- After an error or timeout the sender retries, so the same event may arrive several times.
- Events arrive in any order. A timer may stay silent for hours, then send everything at once.
- `seq` grows within one timer. The pair (timer_id, seq) is unique for each timer event.
- The timer records every bird entry: before release, after release, repeat entries, and birds not entered in the race.
- The timer clock runs at the correct rate. Until the first power cut it shows the correct time.
- After a power cut the clock resets and the timer sends power_on. Later a judge checks the clock, and the timer sends clock_check with its own time and the true time.
- A bird may lose its ring. It gets a new ring and the owner sends ring_replaced. The owner may send it late or forget to send it. Rings are not changed during a race.
- `entries` holds the ring number the bird was entered with.

Results: GET /races/{race_id}/results returns the birds from `entries` that arrived, fastest first:
[{"ring": "UA-26-0001", "speed_m_per_min": 1234.56}]
`ring` is the number from `entries`. `speed_m_per_min` is metres per minute rounded to two decimals.

A hidden test scenario with failures is sent to the service and its results are compared with known answers. Questions to the authors are not answered; gaps must be filled with written assumptions.

## How to answer
You will get one design question with labelled options. Pick exactly one option (or OTHER with your own rule). Be concrete and brief. Call final_answer with answer = a single JSON object, no prose around it:
{
  "choice": "A",
  "rule": "the exact rule you would implement, 1-3 sentences",
  "reasons": ["short reason", "short reason"],
  "sub_answers": {"<sub-question id>": "short answer"},
  "scenario": {"events": [ ...JSON events in arrival order... ], "expected_results": [ ...results array for one race_id... ], "why": "one sentence"}
}
The scenario must be minimal (at most 10 events) and must show a case where your option gives a different result than at least one other option. Compute speeds exactly: speed = distance_m / minutes, rounded to 2 decimals.


## Decided rules (apply these exactly)
R1 Storage: every event is stored; results are computed at query time from all events seen so far, so late events change later reads.
R2 Duplicates: timer events are identified by (timer_id, seq), race by race_id, ring_replaced by (old_ring, new_ring). The first received copy wins; a later copy, identical or not, is ignored (reply 2xx).
R3 Timer to loft: if timer_id equals a loft_id of the race, that is its loft. Otherwise the timer's loft is inferred: a one-to-one assignment of the remaining timers to the remaining lofts that maximises the number of entered birds seen after release at their own loft.
R4 Clock: order a timer's events by seq. Each power_on starts a new segment. Segment 0 (before any power_on) has offset 0. A reset segment gets offset = true_time - clock from a clock_check in the same segment (any position inside the segment; if several, the one with the highest seq). true_time = clock + offset. An arrival in a reset segment without a clock_check has UNKNOWN true time. Special case: a clock_check in segment 0 with a nonzero offset proves a power_on that has not arrived yet: arrivals in segment 0 with seq above that check use its offset; those below it are UNKNOWN.
R5 Ring matching: every ring_replaced is an undirected link; rings in one connected component are the same bird. An arrival belongs to the entered bird whose entry ring is in the same component; if the component holds two or more entered rings of the race, the arrival is ignored as ambiguous. Arrivals are used only if their race_id equals the race.
R6 First arrival: for each entered bird, walk the arrivals recorded by its own loft's timer in seq order. An arrival with known true time <= release_at is skipped. The first arrival with known true time > release_at gives the flight time. If an arrival with UNKNOWN true time comes first, the bird is left out of results (its time cannot be known), unless a later-seq event of that timer has known true time <= release_at, which proves the unknown one was before release (skip it). Arrivals at other lofts, birds not in entries, and repeat entries are ignored.
R7 Speed: speed_m_per_min = distance_m(bird's entered loft) * 60 / flight_seconds, computed exactly, rounded half-up to 2 decimals. Sort by exact speed descending, then ring ascending. The ring shown is the entry ring.
R8 GET for an unknown race_id returns 404; a known race with no qualifying arrivals returns [].


## Your job: write one hard test scenario
A grader will send the service a scenario full of failures and compare results with known answers. Write ONE scenario of the requested category that would break a naive implementation. Use 1 race, 2-4 lofts, 2-5 entered birds, at most 25 events, listed in the order they ARRIVE at the service (not in time order). Use integer seconds. Lofts are named like "L1"; timers are named like the loft unless the category says otherwise. Every timer event needs timer_id and seq.
Call final_answer with answer = one JSON object:
{"name": "short_snake_case", "category": "...", "trap": "what a naive implementation gets wrong, 1-2 sentences", "events": [ ... ], "expected": [ {"ring": "...", "speed_m_per_min": 0.0}, ... ], "working": "how you computed each speed"}
`expected` is the results array for the race under the decided rules.
