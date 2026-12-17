

## Your job: write one hard test scenario
A grader will send the service a scenario full of failures and compare results with known answers. Write ONE scenario of the requested category that would break a naive implementation. Use 1 race, 2-4 lofts, 2-5 entered birds, at most 25 events, listed in the order they ARRIVE at the service (not in time order). Use integer seconds. Lofts are named like "L1"; timers are named like the loft unless the category says otherwise. Every timer event needs timer_id and seq.
Call final_answer with answer = one JSON object:
{"name": "short_snake_case", "category": "...", "trap": "what a naive implementation gets wrong, 1-2 sentences", "events": [ ... ], "expected": [ {"ring": "...", "speed_m_per_min": 0.0}, ... ], "working": "how you computed each speed"}
`expected` is the results array for the race under the decided rules.
