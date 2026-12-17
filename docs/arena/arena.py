#!/usr/bin/env python3
"""Agent arena runner: spawn one swarm batch, wait, save raw results.

Uses the stdlib swarm client from the swarm-harness repo (SWARM_HARNESS env, default
~/Desktop/Repos/swarm-harness). The token is read there from .env and never written here.

  python3 docs/arena/arena.py run TASKS.json --label L --model M --system FILE \
      [--parallelism N] [--max-usd X] [--timeout-minutes T]

TASKS.json is a list of {"id": ..., "text": ...}. Raw results go to docs/arena/raw/L.json
with the task ids, model, wall time and token totals.
"""
import argparse, json, os, pathlib, sys, time

HERE = pathlib.Path(__file__).resolve().parent
HARNESS = pathlib.Path(os.environ.get("SWARM_HARNESS", "~/Desktop/Repos/swarm-harness")).expanduser()
sys.path.insert(0, str(HARNESS / "scripts"))
import swarm  # noqa: E402


def run(tasks, label, model, system, parallelism, max_usd, timeout):
    t0 = time.monotonic()
    spawned = swarm.call("spawn", tasks=[t["text"] for t in tasks], model=model, label=label,
                         system=system, tools=[], parallelism=parallelism, max_usd=max_usd,
                         timeout_minutes=timeout)
    batch = spawned["batch"]
    print("batch", batch, model, len(tasks), "tasks", flush=True)
    while True:
        try:
            st = swarm.call("status", batch=batch)
        except SystemExit as e:  # the stdlib client exits on HTTP errors (gateway 502 seen once)
            print("  status error, retrying:", str(e)[:120], flush=True)
            time.sleep(30)
            continue
        if st.get("pending", 0) + st.get("running", 0) == 0:
            break
        print(f"  {int(time.monotonic() - t0)}s pending={st.get('pending')} running={st.get('running')} "
              f"ok={st.get('succeeded')} failed={st.get('failed')}", flush=True)
        time.sleep(15)
    res = swarm.call("results", batch=batch)
    rows = res if isinstance(res, list) else res.get("results", [])
    for r in rows:
        r["task_id"] = tasks[r["index"]]["id"]
    tok = {k: sum((r.get("tokens") or {}).get(k, 0) for r in rows) for k in ("input", "output", "cache_read")}
    out = {"batch": batch, "label": label, "model": model, "parallelism": parallelism, "max_usd": max_usd,
           "wall_seconds": round(time.monotonic() - t0, 1), "tokens": tok, "spawn_reply": spawned,
           "answered": sum(r.get("status") == "answered" for r in rows), "total": len(rows), "rows": rows}
    p = HERE / "raw" / f"{label}.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(f"saved {p} answered {out['answered']}/{out['total']} wall {out['wall_seconds']}s tokens {tok}")
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("tasks"); r.add_argument("--label", required=True)
    r.add_argument("--model", default="deepseek-v4.1-flash"); r.add_argument("--system", required=True)
    r.add_argument("--parallelism", type=int, default=20); r.add_argument("--max-usd", type=float, default=1)
    r.add_argument("--timeout-minutes", type=int, default=20)
    a = ap.parse_args()
    tasks = json.loads(pathlib.Path(a.tasks).resolve().read_text())
    system = pathlib.Path(a.system).resolve().read_text()
    run(tasks, a.label, a.model, system, a.parallelism, a.max_usd, a.timeout_minutes)


if __name__ == "__main__":
    main()
