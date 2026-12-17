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


## Question list

### q1_clock: Clock correction
Question q1_clock. A timer's clock resets on power_on; a later clock_check gives (clock, true_time), so offset = true_time - clock. Events of one timer are ordered by seq, not by clock: the arrivals between a power_on (seq p) and the next clock_check (seq c > p) belong to that reset segment. Arrivals before the first power_on use clock as true time. How should the service treat an arrival that belongs to a reset segment for which NO clock_check has arrived yet (it may arrive hours later)?
A) Exclude it from results until a clock_check for that segment arrives; results are recomputed when it does.
B) Include it as provisional using the raw clock, and recompute when the check arrives.
C) Include it, estimating true time by another method (e.g. assume the clock reset to a known epoch, or interpolate from other timers).
D) Ignore the reset entirely and always use raw clock.
OTHER) your own rule.
Sub-questions (answer in sub_answers): s1: several power_on events before a single clock_check - does the check correct all segments or only the last one? s2: a clock_check with no prior power_on - what does it mean and what do you do? s3: a clock_check whose seq lies before an arrival but there is a later power_on before that arrival - which offset applies?

### q2_timer_loft: Mapping timer_id to loft_id
Question q2_timer_loft. arrival events carry timer_id, while race entries and distances use loft_id. The protocol never defines how a timer maps to a loft. Which rule?
A) Assume timer_id == loft_id (one timer per loft, same identifier) and record it as an explicit assumption.
B) Ignore the timer's loft: compute speed from the entered bird's loft (entries.loft_id) no matter which timer recorded it.
C) Learn the mapping from data (e.g. the loft of entered birds most often seen at that timer).
D) Require a separate registration event/config mapping timer to loft; without it arrivals are rejected.
OTHER) your own rule.
Sub-questions: s1: under your rule, what happens to an entered bird recorded by a timer that is not its own loft's timer (it visited a neighbour)? s2: what if a timer_id matches no loft_id in the race?

### q3_rings: Ring replacement
Question q3_rings. A bird can lose its ring and get a new one; the owner sends ring_replaced {old_ring, new_ring}, possibly late (after the race) or never. Rings are not changed during a race. Results must report the ring from entries. How should arrivals be matched to entries?
A) Resolve at query time: build a ring alias graph from all ring_replaced events seen so far (follow chains old->new->newer both ways) and map every arrival ring to the entered ring; results always reflect the latest knowledge.
B) Resolve at ingest time: when an arrival arrives, map it using replacements known at that moment; late ring_replaced does not change stored arrivals.
C) Use only the exact ring from entries; ignore ring_replaced for results.
D) Use ring_replaced, but only replacements whose timing is consistent (e.g. replacement known before release_at).
OTHER) your own rule.
Sub-questions: s1: chain A->B then B->C, entry is A, arrival is C - who arrived? s2: a ring_replaced is never sent and the bird arrives with an unknown new ring - what happens? s3: if two entered rings resolve to the same physical bird, or one arrival ring maps to two entries, what do you do? s4: does 'rings are not changed during a race' let you ignore direction/time of replacement?

### q4_idempotency: Idempotency and ordering
Question q4_idempotency. Senders retry, so duplicates happen; events arrive in any order and may be hours late, possibly after results were already read. Timer events are unique by (timer_id, seq). race and ring_replaced events have no seq. How should ingestion work?
A) Store every event raw in an append-only log, dedupe timer events on (timer_id, seq) and other events on a content hash; compute results at query time from all stored events, so late events simply change later reads.
B) Same as A, but a race event re-sent with different content REPLACES the earlier one (last write wins by arrival).
C) Same as A, but a race event re-sent with different content is REJECTED (4xx) and the first one is kept.
D) Process events incrementally into materialised results at ingest time and patch them when late events arrive.
OTHER) your own rule.
Sub-questions: s1: same (timer_id, seq) arrives twice with DIFFERENT content - accept, reject, or keep first? what HTTP code? s2: an arrival arrives before its race event - accept with 2xx? s3: should GET results expose that they may still change (e.g. a provisional flag), given the required response format is a bare array?

### q5_arrivals: Arrival rules
Question q5_arrivals. Flight time = from release_at to the bird's FIRST entry into its loft after release, in true time (after clock correction). Pick the rule set for edge cases.
A) Strictly after: an arrival counts only if true_time > release_at; first such arrival per entered bird at its own loft; birds not in entries are ignored; entries at other lofts are ignored; speed rounded half-up to 2 decimals; ties ordered by ring ascending; race with no arrivals returns [].
B) Like A, but an arrival exactly at release_at (true_time == release_at) counts too (with zero flight time excluded to avoid division by zero only when equal).
C) Like A, but rounding is banker's (half-even) to 2 decimals.
D) Like A, but an entered bird's arrival at ANY loft counts, using that loft's distance.
OTHER) your own rule set.
Sub-questions: s1: arrival at exactly release_at - count or not? s2: rounding mode and what you round (speed only, never intermediate values)? s3: tie order when two speeds are equal after rounding? s4: what does GET return for an unknown race_id vs a known race with zero arrivals? s5: a bird's arrival before release followed by one after release - which counts?

### q6_dispute_sim: The one dispute and the simulator
Question q6_dispute_sim. Members argue about: whose bird is fastest (results), whose loft cheats with time, which bird is reliable and which keeps getting lost, and whether weather matters. Only ONE extra dispute should be closed well in a 4-hour build. A timer simulator must also run in docker compose and send events while the app runs.
Pick the dispute:
A) Loft clock honesty: per-timer audit of power_on/clock_check, offsets, segments without checks, suspicious patterns (e.g. power cut right before arrivals, large offsets).
B) Bird reliability across the season: per-bird races entered, arrived, lost, average speed and rank.
C) Weather influence: correlate speeds with weather data attached to races.
D) Season leaderboard (points per race) only.
OTHER) your own.
Sub-questions: s1: in 1-2 sentences, how would you show the chosen dispute (endpoint and fields)? s2: list the failures the simulator should inject so a demo shows the hard cases (pick from: duplicates, out-of-order, long silence then burst, power_on with late clock_check, power_on never checked, ring replacement late/never, pre-release entries, unentered birds, neighbour-loft visits, repeat entries, others). s3: should the simulator be deterministic (seeded) and also able to print the expected results it believes are correct?
