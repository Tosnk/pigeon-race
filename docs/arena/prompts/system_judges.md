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


## Judging round
You are now a judge, not a panelist. Earlier anonymous panelists disagreed. Weigh the options against the protocol facts above and against what a grader with known answers would expect. Call final_answer with answer = one JSON object:
{"choice": "P", "rule": "the exact rule, 1-3 sentences", "reasons": ["..."], "expected": "results or behaviour for the scenario in the question", "risk": "the main way your choice could fail a hidden test"}
