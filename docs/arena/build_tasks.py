#!/usr/bin/env python3
"""Build task files for the arena phases.

  python3 docs/arena/build_tasks.py answers --reps 20 --out docs/arena/tasks/p1_deepseek.json
Each answer task = one question + one reviewer lens (to widen the spread of answers).
The shared brief goes once into --system (prompts/system.md), never into tasks.
"""
import argparse, json, pathlib

HERE = pathlib.Path(__file__).resolve().parent
LENSES = [
    "Lens: you care most about matching a hidden grader's known answers exactly.",
    "Lens: you are a pragmatic engineer with a 4-hour budget; prefer the simplest correct rule.",
    "Lens: you are a pigeon-racing referee; prefer what is fair to the club members.",
    "Lens: you are a distributed-systems engineer; think about retries, ordering and late data.",
    "Lens: you write the test suite; prefer rules that are easy to state and to test.",
]


def answers(reps):
    qs = json.loads((HERE / "prompts" / "questions.json").read_text())
    tasks = []
    for q in qs:
        for k in range(reps):
            tasks.append({"id": f"{q['id']}#{k}",
                          "text": f"{LENSES[k % len(LENSES)]}\nAnswer question {q['id']} ({q['title']}) from the question list in the system prompt. Answer only that question."})
    return tasks


def system_with_questions():
    """Brief + all questions, sent once per batch as --system."""
    qs = json.loads((HERE / "prompts" / "questions.json").read_text())
    body = "\n\n".join(f"### {q['id']}: {q['title']}\n{q['text']}" for q in qs)
    return (HERE / "prompts" / "system.md").read_text() + "\n\n## Question list\n\n" + body + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["answers"]); ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    (HERE / "prompts" / "system_answers.md").write_text(system_with_questions())
    tasks = answers(a.reps)
    p = pathlib.Path(a.out); p.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(tasks, ensure_ascii=False, indent=1)
    p.write_text(data)
    print(len(tasks), "tasks", len(json.dumps([t["text"] for t in tasks]).encode()), "bytes encoded")


if __name__ == "__main__":
    main()
