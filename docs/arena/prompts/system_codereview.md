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

## Your job: hostile code review
Below are the spec (in Ukrainian) and the code. Find REAL defects: a wrong result on a plausible grader scenario, a valid event answered with 4xx/5xx, lost data, a race condition, a compose start-up failure, or a spec requirement the code does not meet. Trace the code before claiming anything. No style remarks, no feature requests. At most 3 issues; an empty list is a good answer if you find nothing.
Keep your reasoning short (under 4000 words). Call final_answer with answer = one JSON object: {"issues":[{"severity":"high|medium|low","file":"...","problem":"...","reproduce":"minimal events or steps","fix":"..."}]}

==== docs/spec.md ====
# Специфікація

Специфікація виведена з [`architecture.md`](architecture.md). Кожна вимога має ID. Кожен тест у `tests/` має ID вимоги на початку назви (`test_clk3_…`), а `tests/test_traceability.py` падає, якщо якась вимога лишилась без тесту. Еталон правил це [`docs/arena/oracle.py`](arena/oracle.py); застосунок мусить збігатися з ним.

Терміни: **подія таймера** це `arrival`, `power_on` або `clock_check`. **Справжній час** це час після корекції годинника. **Записаний птах** це рядок з `entries`.

## 1. API

| ID | Вимога |
|---|---|
| API-1 | `POST /events` приймає одну JSON-подію на запит. Прийнята подія отримує `200` і тіло `{"status": "stored" \| "duplicate" \| "conflict"}`. Будь-яка 2xx означає «прийнято». |
| API-2 | Невалідна подія (не JSON-обʼєкт, невідомий `type`, немає обовʼязкового поля, нерозбірний час, `seq` не ціле число) отримує `422` і не зберігається. |
| API-3 | `GET /races/{race_id}/results` повертає `200` і JSON-масив `[{"ring": "...", "speed_m_per_min": 1234.56}]`. Швидкість записана числом з рівно двома знаками після крапки. Невідома гонка (немає події `race`) повертає `404`. Відома гонка без результатів повертає `[]`. |
| API-4 | `GET /health` повертає `200 {"status": "ok"}`, коли база доступна. |
| API-5 | `GET /timers/{timer_id}/clock-audit` повертає аудит одного таймера (розділ 6), а невідомий таймер дає `404`. `GET /clock-audit` повертає зведення по всіх таймерах, спершу ті, що мають прапорці. |
| API-6 | `GET /races` повертає список гонок `[{"race_id", "release_at", "entries"}]` для зручності рецензента. |

Обовʼязкові поля подій (протокол):

| `type` | поля |
|---|---|
| `race` | `race_id`, `release_at`, `entries` (список `{ring, loft_id}`), `distances_m` (обʼєкт `loft_id → метри`) |
| `arrival` | `timer_id`, `seq`, `race_id`, `ring`, `clock` |
| `power_on` | `timer_id`, `seq`, `clock` |
| `clock_check` | `timer_id`, `seq`, `clock`, `true_time` |
| `ring_replaced` | `old_ring`, `new_ring` |

Зайві поля ігноруються. Числові ідентифікатори (`timer_id`, `ring`, `loft_id`, `race_id`) приводяться до рядка.

## 2. Прийом подій

| ID | Вимога |
|---|---|
| ING-1 | Ключ дедуплікації: `t:{timer_id}:{seq}` для подій таймера, `race:{race_id}`, `ring:{a}:{b}` для `ring_replaced`, де `a ≤ b`. Перша прийнята копія виграє. Точний повтор отримує `duplicate`. |
| ING-2 | Повтор з тим самим ключем, але іншим вмістом (після нормалізації часу й ідентифікаторів), отримує `conflict`, пишеться в таблицю `conflicts` і не впливає на результати. |
| ING-3 | `ring_replaced` з переставленими `old_ring` і `new_ring` вважається тією самою подією. |
| ING-4 | Подія, що прийшла раніше за свою `race`, приймається і враховується, щойно `race` прийде. |
| ING-5 | Час розбирається з ISO 8601 точно (дробові секунди без втрат, `Z` або зсув `±HH:MM`). `distances_m` читаються як десяткові числа без перетворення у `float`. |
| ING-6 | Події зберігаються в PostgreSQL на іменованому томі і переживають `docker compose down` і наступний `up`. |

## 3. Годинник

| ID | Вимога |
|---|---|
| CLK-1 | Події таймера впорядковуються за `seq`. Кожен `power_on` відкриває новий сегмент. Сегмент 0 має неявну точку перевірки зі зсувом 0 на початку. |
| CLK-2 | `clock_check` це точка перевірки зі зсувом `true_time - clock`. Вона виправляє події свого сегмента і до, і після себе. |
| CLK-3 | Сегмент після `power_on` без жодної перевірки має невідомий час. |
| CLK-4 | Між двома сусідніми точками з різним зсувом час невідомий; з однаковим зсувом діє цей зсув. До першої точки діє її зсув, після останньої діє зсув останньої. |
| CLK-5 | Наслідок CLK-1 і CLK-4: ненульова перевірка в сегменті 0 робить невідомими події до неї, а події після неї отримують її зсув. Коли пізній `power_on` приходить, результат перераховується. |

## 4. Голубʼятні й кільця

| ID | Вимога |
|---|---|
| MAP-1 | Таймер, чий `timer_id` дорівнює `loft_id` гонки, належить цій голубʼятні. |
| MAP-2 | Решта таймерів, що мають прибуття з цим `race_id`, зіставляються один-до-одного з рештою голубʼятень гонки. Вага пари дорівнює кількості різних записаних птахів цієї голубʼятні, яких таймер бачив із відомим справжнім часом після випуску. Таймер отримує голубʼятню, лише якщо вона однакова в усіх розподілах з максимальною сумою і має додатну вагу. Інакше він лишається без голубʼятні. |
| MAP-3 | Прибуття птаха на таймер не його голубʼятні не рахується. |
| RNG-1 | Кожен `ring_replaced` це неорієнтоване ребро. Кільця однієї компоненти звʼязності належать одному птаху, незалежно від порядку і часу надходження замін. |
| RNG-2 | Прибуття, чия компонента містить два або більше кілець з `entries` гонки, ігнорується. |
| RNG-3 | Прибуття з кільцем, не повʼязаним з жодним записаним кільцем, ігнорується. |

## 5. Результати

| ID | Вимога |
|---|---|
| ARR-1 | Для записаного птаха переглядаються прибуття таймера його голубʼятні в порядку `seq`. Прибуття з відомим часом `<= release_at` пропускається. Перше з часом `> release_at` дає час польоту. |
| ARR-2 | Прибуття з невідомим часом, що трапилось першим, виключає птаха. Виняток: пізніша за `seq` подія того самого таймера має відомий час `<= release_at`, тоді прибуття пропускається як доведено раннє. |
| ARR-3 | Враховуються лише прибуття з `race_id` гонки. Птахи не з `entries` і голубʼятні без запису в `distances_m` результатів не дають. У результаті завжди кільце з `entries`. |
| ARR-4 | `speed_m_per_min = distance_m × 60 / flight_seconds` рахується точними дробами й округлюється ROUND_HALF_UP до 2 знаків лише в кінці. |
| ARR-5 | Сортування: точна швидкість за спаданням, далі кільце за зростанням. |
| ARR-6 | Результат не залежить від порядку надходження подій і від точних дублікатів. |
| ARR-7 | Застосунок дає той самий результат, що й `oracle.py`, на всіх фікстурах `docs/arena/scenarios/*.json`. |

## 6. Аудит годинників (суперечка «чия голубʼятня мухлює з часом»)

| ID | Вимога |
|---|---|
| AUD-1 | Для таймера аудит повертає сегменти `{index, power_on_seq, power_on_clock, checks: [{seq, offset_seconds}], status, implicit_reset, arrivals, arrivals_unknown_time}`. `status` приймає значення `initial` (сегмент 0 без суперечностей), `checked`, `unchecked` або `inconsistent` (є ділянка з невідомим часом між точками). |
| AUD-2 | Прапорці `{code, detail}`: `unchecked_segment_with_arrivals`, `nonzero_check_without_power_on`, `checks_disagree`, `conflicting_duplicate`, `power_on_near_release`. Останній ставиться, якщо справжній час `power_on` (відомий лише в перевіреному сегменті) лежить ближче ніж за 30 хвилин до `release_at` будь-якої гонки. |

## 7. Симулятор

| ID | Вимога |
|---|---|
| SIM-1 | Симулятор детермінований за `SEED`. Той самий `SEED` дає ті самі події, тож повторний запуск лише дедуплікується. |
| SIM-2 | Сезон містить збої: дублікати, перемішаний порядок, таймер, що мовчить і надсилає все разом, `power_on` з пізньою перевіркою, `power_on` без перевірки, нечесне скидання перед випуском, пізню заміну кільця, ланцюг замін, ненадіслану заміну, заходи до випуску й рівно у випуск, незаписаних птахів, візити до сусідів, повторні заходи, подію `race` після прибуттів. |
| SIM-3 | Симулятор записує надіслані події і свою «істину»: справжні часи, швидкості та птахів, чий збій зроблено непізнаваним. Будь-яка швидкість, яку оракул публікує на цих подіях, дорівнює істинній. Птах відсутній лише тоді, коли симулятор позначив його непізнаваним. Це виконується в обох режимах ідентифікаторів (`timer_id = loft_id` і окремі `T-…`). |
| SIM-4 | Після сезону симулятор продовжує додавати нові гонки з інтервалом `LIVE_INTERVAL`, поки працює. |

## 8. Експлуатація

| ID | Вимога |
|---|---|
| OPS-1 | `docker compose up` піднімає `db`, `app` і `simulator`. `app` чекає здорову `db`, `simulator` чекає здоровий `app`. Схему створює `app` на старті. |
| OPS-2 | Лише безкоштовні мультиархітектурні образи (`python:3.12-slim`, `postgres:16`), без хмарних акаунтів і ключів. |
| OPS-3 | `scripts/check.sh` порівнює працюючий застосунок з оракулом і з істиною симулятора і перевіряє прапорці аудиту для навмисно зіпсованих таймерів. |
| OPS-4 | `scripts/persistence.sh` запамʼятовує результати, робить `down` і `up` і перевіряє, що результати ті самі. |

OPS-1, OPS-2, OPS-4 і ING-6 перевіряються скриптами на працюючому стеку, а не pytest. Їхні pytest-тести перевіряють статичну частину (compose-файл, теги образів).

## 9. Критерії приймання

1. `docker compose run --rm app pytest` проходить повністю.
2. Після `docker compose up -d --build` скрипт `scripts/check.sh` завершується з кодом 0.
3. `scripts/persistence.sh` завершується з кодом 0.
4. Усе це відтворюється з чистого клону репозиторію.

## 10. Трасування

Таблицю «вимога → тести» генерує `python3 scripts/trace.py`. Її копія (на момент здачі) є в [`REPORT.md`](../REPORT.md#трасування).

==== app/timeparse.py ====
"""Exact ISO 8601 parsing (spec ING-5): seconds since the Unix epoch as a Fraction, no rounding."""
import re
from datetime import date
from fractions import Fraction

_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[Tt](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?([Zz]|[+-]\d{2}:\d{2})$")
_EPOCH = date(1970, 1, 1).toordinal()


def parse_ts(s: str) -> Fraction:
    if not isinstance(s, str):
        raise ValueError("time must be a string")
    m = _RE.match(s.strip())
    if not m:
        raise ValueError(f"not an ISO 8601 UTC time: {s!r}")
    y, mo, d, h, mi, sec, frac, tz = m.groups()
    h, mi, sec = int(h), int(mi), int(sec)
    if h > 23 or mi > 59 or sec > 59:
        raise ValueError(f"time out of range: {s!r}")
    days = date(int(y), int(mo), int(d)).toordinal() - _EPOCH  # raises ValueError on a bad date
    total = Fraction(days * 86400 + h * 3600 + mi * 60 + sec)
    if frac:
        total += Fraction(int(frac), 10 ** len(frac))
    if tz not in ("Z", "z"):
        sign = 1 if tz[0] == "+" else -1
        th, tm = int(tz[1:3]), int(tz[4:6])
        total -= sign * (th * 3600 + tm * 60)
    return total

==== app/core.py ====
"""Pure race logic: no I/O. Spec: docs/spec.md. Reference: docs/arena/oracle.py (must agree, ARR-7).

Events are plain dicts (the normalized payloads stored in the DB). Everything is recomputed
from the full event list on every call, so arrival order and lateness do not matter.
"""
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from app.timeparse import parse_ts

TIMER_TYPES = ("arrival", "power_on", "clock_check")
NEAR_RELEASE_SECONDS = 30 * 60


# ---------------------------------------------------------------- identity (ING-1..3)

def dedupe_key(e: dict) -> str:
    t = e.get("type")
    if t in TIMER_TYPES:
        return f"t:{e['timer_id']}:{e['seq']}"
    if t == "race":
        return f"race:{e['race_id']}"
    if t == "ring_replaced":
        a, b = sorted((str(e["old_ring"]), str(e["new_ring"])))
        return f"ring:{a}:{b}"
    raise ValueError(f"unknown event type {t!r}")


def canonical(e: dict) -> dict:
    """Comparable form: same instant written differently, or int vs str ids, compare equal."""
    t = e["type"]
    if t == "race":
        return {"type": t, "race_id": str(e["race_id"]), "release_at": str(parse_ts(e["release_at"])),
                "entries": sorted((str(x["ring"]), str(x["loft_id"])) for x in e["entries"]),
                "distances_m": {str(k): str(Fraction(str(v))) for k, v in e["distances_m"].items()}}
    if t == "ring_replaced":
        return {"type": t, "link": dedupe_key(e)}
    out = {"type": t, "timer_id": str(e["timer_id"]), "seq": int(e["seq"]), "clock": str(parse_ts(e["clock"]))}
    if t == "arrival":
        out.update(race_id=str(e["race_id"]), ring=str(e["ring"]))
    if t == "clock_check":
        out["true_time"] = str(parse_ts(e["true_time"]))
    return out


def dedupe(events):
    seen, out = set(), []
    for e in events:
        k = dedupe_key(e)
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


# ---------------------------------------------------------------- clock (CLK-1..5)

def segments(timer_events):
    """Split one timer's events (deduped) into power_on segments with check points.

    Returns a list of dicts: {"power_on": event|None, "events": [...], "checkpoints": [(seq, offset)],
    "times": {seq: Fraction|None}}. Segment 0 has an implicit check point (-inf, 0).
    """
    evs = sorted(timer_events, key=lambda e: int(e["seq"]))
    segs = [{"power_on": None, "events": []}]
    for e in evs:
        if e["type"] == "power_on":
            segs.append({"power_on": e, "events": [e]})
        else:
            segs[-1]["events"].append(e)
    for i, sg in enumerate(segs):
        cps = [(int(e["seq"]), parse_ts(e["true_time"]) - parse_ts(e["clock"]))
               for e in sg["events"] if e["type"] == "clock_check"]
        if i == 0:
            cps = [(float("-inf"), Fraction(0))] + cps
        sg["checkpoints"] = cps
        sg["times"] = {int(e["seq"]): _true_time(e, cps) for e in sg["events"]}
    return segs


def _true_time(e, cps):
    if not cps:
        return None
    s = int(e["seq"])
    if s < cps[0][0]:
        off = cps[0][1]
    elif s >= cps[-1][0]:
        off = cps[-1][1]
    else:
        j = max(k for k, cp in enumerate(cps) if cp[0] <= s)
        off = cps[j][1] if cps[j][1] == cps[j + 1][1] else None
    return None if off is None else parse_ts(e["clock"]) + off


def true_times(timer_events):
    out = {}
    for sg in segments(timer_events):
        out.update(sg["times"])
    return out


# ---------------------------------------------------------------- rings (RNG-1..3)

class _Rings:
    def __init__(self, events):
        self.parent = {}
        for e in events:
            if e["type"] == "ring_replaced":
                a, b = self.find(str(e["old_ring"])), self.find(str(e["new_ring"]))
                if a != b:
                    self.parent[a] = b

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x


# ---------------------------------------------------------------- timer -> loft (MAP-1..3)

def _max_assignment(w):
    """Hungarian algorithm on a square matrix of weights (maximize). Returns (total, col_of_row)."""
    n = len(w)
    INF = float("inf")
    cost = [[-x for x in row] for row in w]
    u, v, p, way = [0] * (n + 1), [0] * (n + 1), [0] * (n + 1), [0] * (n + 1)
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = [INF] * (n + 1), [False] * (n + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], INF, 0
            for j in range(1, n + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    col = [0] * n
    for j in range(1, n + 1):
        if p[j]:
            col[p[j] - 1] = j - 1
    return sum(w[i][col[i]] for i in range(n)), col


def infer_lofts(free_timers, free_lofts, weight):
    """MAP-2: map a timer only if its loft is the same in every maximum assignment and weight > 0."""
    if not free_timers or not free_lofts:
        return {}
    n = max(len(free_timers), len(free_lofts))
    w = [[0] * n for _ in range(n)]
    for i, t in enumerate(free_timers):
        for j, lo in enumerate(free_lofts):
            w[i][j] = weight(t, lo)
    best, col = _max_assignment(w)
    out = {}
    if best <= 0:
        return out
    forbid = -(10 ** 9)
    for i, t in enumerate(free_timers):
        j = col[i]
        if j >= len(free_lofts) or w[i][j] <= 0:
            continue
        saved, w[i][j] = w[i][j], forbid
        alt, _ = _max_assignment(w)
        w[i][j] = saved
        if alt < best:
            out[t] = free_lofts[j]
    return out


# ---------------------------------------------------------------- results (ARR-1..7)

def compute_results(events, race_id):
    """None for an unknown race; else [(entry_ring, Decimal speed)] sorted per ARR-5."""
    race_id = str(race_id)
    events = dedupe(events)
    race = next((e for e in events if e["type"] == "race" and str(e["race_id"]) == race_id), None)
    if race is None:
        return None
    release = parse_ts(race["release_at"])
    distances = {str(k): Fraction(str(v)) for k, v in race["distances_m"].items()}
    entries = {}
    for en in race["entries"]:
        entries.setdefault(str(en["ring"]), str(en["loft_id"]))
    rings = _Rings(events)
    comp_entries = {}
    for ring in entries:
        comp_entries.setdefault(rings.find(ring), []).append(ring)

    timers = {}
    for e in events:
        if e["type"] in TIMER_TYPES:
            timers.setdefault(str(e["timer_id"]), []).append(e)
    tt = {tid: true_times(evs) for tid, evs in timers.items()}

    def owner(e):
        if str(e.get("race_id")) != race_id:
            return None
        rs = comp_entries.get(rings.find(str(e["ring"])), [])
        return rs[0] if len(rs) == 1 else None

    lofts = set(distances)
    loft_of = {tid: tid for tid in timers if tid in lofts}
    free_timers = sorted(t for t, evs in timers.items() if t not in loft_of and any(
        e["type"] == "arrival" and str(e.get("race_id")) == race_id for e in evs))
    free_lofts = sorted(lofts - set(loft_of.values()))
    seen_home = {}
    for t in free_timers:
        birds = set()
        for e in timers[t]:
            if e["type"] == "arrival":
                v = tt[t][int(e["seq"])]
                b = owner(e) if v is not None and v > release else None
                if b:
                    birds.add(b)
        seen_home[t] = birds
    loft_of.update(infer_lofts(free_timers, free_lofts,
                               lambda t, lo: sum(1 for b in seen_home[t] if entries[b] == lo)))

    by_loft = {}
    for tid, lo in loft_of.items():
        by_loft.setdefault(lo, []).append(tid)

    out = []
    for ring, loft in entries.items():
        if loft not in distances:
            continue
        flight = None
        for tid in sorted(by_loft.get(loft, [])):
            own = sorted(timers[tid], key=lambda e: int(e["seq"]))
            times = tt[tid]
            for i, e in enumerate(own):
                if e["type"] != "arrival" or owner(e) != ring:
                    continue
                v = times[int(e["seq"])]
                if v is None:
                    later = (times[int(x["seq"])] for x in own[i + 1:])
                    if any(x is not None and x <= release for x in later):
                        continue  # ARR-2: proven to be before release
                    break
                if v <= release:
                    continue
                flight = v - release
                break
            if flight is not None:
                break
        if flight is None:
            continue
        exact = distances[loft] * 60 / flight
        out.append((exact, ring))
    out.sort(key=lambda x: (-x[0], x[1]))
    return [(ring, _round2(s)) for s, ring in out]


def _round2(f: Fraction) -> Decimal:
    return (Decimal(f.numerator) / Decimal(f.denominator)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def results_json(events, race_id):
    """Same shape as oracle.results: list of {"ring", "speed_m_per_min": float} or None."""
    r = compute_results(events, race_id)
    return None if r is None else [{"ring": ring, "speed_m_per_min": float(s)} for ring, s in r]


# ---------------------------------------------------------------- clock audit (AUD-1..2)

def clock_audit(events, timer_id, conflicts=()):
    timer_id = str(timer_id)
    events = dedupe(events)
    mine = [e for e in events if e["type"] in TIMER_TYPES and str(e["timer_id"]) == timer_id]
    if not mine:
        return None
    releases = [(str(e["race_id"]), parse_ts(e["release_at"])) for e in events if e["type"] == "race"]
    segs_out, flags = [], []
    for i, sg in enumerate(segments(mine)):
        cps = sg["checkpoints"]
        explicit = [(s, o) for s, o in cps if s != float("-inf")]
        offsets_differ = any(cps[k][1] != cps[k + 1][1] for k in range(len(cps) - 1))
        if i == 0:
            status = "inconsistent" if offsets_differ else "initial"
        elif not explicit:
            status = "unchecked"
        else:
            status = "inconsistent" if offsets_differ else "checked"
        arrivals = [e for e in sg["events"] if e["type"] == "arrival"]
        unknown = sum(1 for e in arrivals if sg["times"][int(e["seq"])] is None)
        po = sg["power_on"]
        segs_out.append({
            "index": i,
            "power_on_seq": int(po["seq"]) if po else None,
            "power_on_clock": po["clock"] if po else None,
            "checks": [{"seq": s, "offset_seconds": float(o)} for s, o in explicit],
            "status": status,
            "implicit_reset": offsets_differ,
            "arrivals": len(arrivals),
            "arrivals_unknown_time": unknown,
        })
        if status == "unchecked" and arrivals:
            flags.append({"code": "unchecked_segment_with_arrivals",
                          "detail": f"segment {i} (power_on seq {po['seq']}): {len(arrivals)} arrivals, no clock_check"})
        if i == 0 and any(o != 0 for _, o in explicit):
            s, o = next((s, o) for s, o in explicit if o != 0)
            flags.append({"code": "nonzero_check_without_power_on",
                          "detail": f"clock_check seq {s} shows offset {float(o):+.0f} s before any power_on"})
        if len({o for _, o in explicit}) > 1:
            flags.append({"code": "checks_disagree",
                          "detail": f"segment {i}: checks give offsets " + ", ".join(f"{float(o):+.0f} s" for _, o in explicit)})
        if po is not None and explicit:
            pt = sg["times"][int(po["seq"])]
            for rid, rel in releases:
                if pt is not None and abs(pt - rel) < NEAR_RELEASE_SECONDS:
                    flags.append({"code": "power_on_near_release",
                                  "detail": f"power_on seq {po['seq']} is {float(pt - rel) / 60:+.1f} min from release of {rid}"})
    for cf in conflicts:
        if cf["dedupe_key"].startswith(f"t:{timer_id}:"):
            flags.append({"code": "conflicting_duplicate",
                          "detail": f"{cf['dedupe_key']} was re-sent with different content; the first copy is kept"})
    return {"timer_id": timer_id, "segments": segs_out, "flags": flags}


def audit_summary(events, conflicts=()):
    ids = sorted({str(e["timer_id"]) for e in events if e["type"] in TIMER_TYPES})
    out = []
    for tid in ids:
        a = clock_audit(events, tid, conflicts)
        out.append({"timer_id": tid, "segments": len(a["segments"]),
                    "arrivals_unknown_time": sum(s["arrivals_unknown_time"] for s in a["segments"]),
                    "flags": sorted({f["code"] for f in a["flags"]})})
    out.sort(key=lambda x: (not x["flags"], x["timer_id"]))
    return out

==== app/models.py ====
"""Event validation (spec API-2, ING-5). Output is the normalized payload stored in the DB."""
from decimal import Decimal
from typing import Annotated, List, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator

from app.timeparse import parse_ts


class _Base(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True, extra="ignore")


def _time(v):
    parse_ts(v)  # raises ValueError -> 422
    return v


def _times(*names):
    return field_validator(*names)(lambda cls, v: _time(v))


class Entry(_Base):
    ring: str
    loft_id: str


class Race(_Base):
    type: Literal["race"]
    race_id: str
    release_at: str
    entries: List[Entry]
    distances_m: dict[str, Decimal]
    check_times = _times("release_at")


class Arrival(_Base):
    type: Literal["arrival"]
    timer_id: str
    seq: int
    race_id: str
    ring: str
    clock: str
    check_times = _times("clock")


class PowerOn(_Base):
    type: Literal["power_on"]
    timer_id: str
    seq: int
    clock: str
    check_times = _times("clock")


class ClockCheck(_Base):
    type: Literal["clock_check"]
    timer_id: str
    seq: int
    clock: str
    true_time: str
    check_times = _times("clock", "true_time")


class RingReplaced(_Base):
    type: Literal["ring_replaced"]
    old_ring: str
    new_ring: str


Event = Annotated[Union[Race, Arrival, PowerOn, ClockCheck, RingReplaced], Field(discriminator="type")]
_adapter = TypeAdapter(Event)


def parse_event(raw) -> dict:
    """Validate one event; return the normalized dict (Decimals become strings). Raises ValueError."""
    if not isinstance(raw, dict):
        raise ValueError("event must be a JSON object")
    return _adapter.validate_python(raw).model_dump(mode="json")

==== app/db.py ====
"""PostgreSQL storage: an append-only event log with a unique dedupe key (spec ING-1, ING-2, ING-6)."""
from psycopg import connect, sql
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app import core

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id          BIGSERIAL PRIMARY KEY,
    dedupe_key  TEXT NOT NULL UNIQUE,
    type        TEXT NOT NULL,
    payload     JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS conflicts (
    id          BIGSERIAL PRIMARY KEY,
    dedupe_key  TEXT NOT NULL,
    payload     JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def open_pool(url: str) -> ConnectionPool:
    pool = ConnectionPool(url, min_size=1, max_size=10, open=True, kwargs={"autocommit": False})
    with pool.connection() as conn:
        conn.execute(SCHEMA)
    return pool


def ensure_database(url: str) -> None:
    """Create the database named in `url` if missing (used for the separate test database)."""
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    info = conninfo_to_dict(url)
    name = info["dbname"]
    admin = make_conninfo(url, dbname="postgres")
    with connect(admin, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


def reset(pool: ConnectionPool) -> None:
    with pool.connection() as conn:
        conn.execute("TRUNCATE events, conflicts RESTART IDENTITY")


def insert_event(pool: ConnectionPool, ev: dict) -> str:
    """Returns 'stored', 'duplicate' or 'conflict'. The first stored copy always wins."""
    key = core.dedupe_key(ev)
    with pool.connection() as conn, conn.transaction():
        row = conn.execute(
            "INSERT INTO events (dedupe_key, type, payload) VALUES (%s, %s, %s) "
            "ON CONFLICT (dedupe_key) DO NOTHING RETURNING id", (key, ev["type"], Jsonb(ev))).fetchone()
        if row:
            return "stored"
        stored = conn.execute("SELECT payload FROM events WHERE dedupe_key = %s", (key,)).fetchone()[0]
        if core.canonical(stored) == core.canonical(ev):
            return "duplicate"
        conn.execute("INSERT INTO conflicts (dedupe_key, payload) VALUES (%s, %s)", (key, Jsonb(ev)))
        return "conflict"


def load_events(pool: ConnectionPool) -> list:
    with pool.connection() as conn:
        return [r[0] for r in conn.execute("SELECT payload FROM events ORDER BY id")]


def load_conflicts(pool: ConnectionPool) -> list:
    with pool.connection() as conn:
        return [{"dedupe_key": k, "payload": p} for k, p in
                conn.execute("SELECT dedupe_key, payload FROM conflicts ORDER BY id")]


def ping(pool: ConnectionPool) -> bool:
    with pool.connection() as conn:
        return conn.execute("SELECT 1").fetchone()[0] == 1

==== app/main.py ====
"""HTTP API (spec section 1). Results are computed from the whole event log on every read."""
import json
import os
from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError

from app import core, db
from app.models import parse_event


def create_app(database_url: str | None = None) -> FastAPI:
    url = database_url or os.environ["DATABASE_URL"]

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.pool = db.open_pool(url)
        yield
        app.state.pool.close()

    app = FastAPI(title="Pigeon race season", lifespan=lifespan)

    @app.post("/events")
    async def post_event(request: Request):
        body = await request.body()
        try:
            raw = json.loads(body, parse_float=Decimal)
            ev = parse_event(raw)
        except ValidationError as e:
            return JSONResponse({"detail": json.loads(e.json(include_url=False))}, status_code=422)
        except (ValueError, TypeError) as e:
            return JSONResponse({"detail": str(e)}, status_code=422)
        return {"status": db.insert_event(request.app.state.pool, ev)}

    @app.get("/races/{race_id}/results")
    def results(race_id: str, request: Request):
        res = core.compute_results(db.load_events(request.app.state.pool), race_id)
        if res is None:
            return JSONResponse({"detail": "race not found"}, status_code=404)
        # speeds written with exactly two decimals, e.g. 1000.00 (API-3)
        body = "[" + ", ".join(
            '{"ring": %s, "speed_m_per_min": %s}' % (json.dumps(ring), s) for ring, s in res) + "]"
        return Response(body, media_type="application/json")

    @app.get("/races")
    def races(request: Request):
        evs = db.load_events(request.app.state.pool)
        return [{"race_id": e["race_id"], "release_at": e["release_at"], "entries": len(e["entries"])}
                for e in evs if e["type"] == "race"]

    @app.get("/timers/{timer_id}/clock-audit")
    def timer_audit(timer_id: str, request: Request):
        pool = request.app.state.pool
        a = core.clock_audit(db.load_events(pool), timer_id, db.load_conflicts(pool))
        if a is None:
            return JSONResponse({"detail": "timer not found"}, status_code=404)
        return a

    @app.get("/clock-audit")
    def audit(request: Request):
        pool = request.app.state.pool
        return core.audit_summary(db.load_events(pool), db.load_conflicts(pool))

    @app.get("/health")
    def health(request: Request):
        return {"status": "ok"} if db.ping(request.app.state.pool) else JSONResponse({"status": "db"}, 503)

    return app


==== simulator/sim.py ====
"""Timer simulator (spec SIM-1..4).

Generates a deterministic season with injected faults, sends it to the app over HTTP, writes what
it sent and its ground truth to /shared, then keeps adding one new race every LIVE_INTERVAL seconds.

The simulator does NOT implement the result rules. Its truth is physical: when each bird really
entered which loft. It only marks birds whose time it deliberately made unknowable (an unchecked
clock segment, a ring replacement that is never sent). scripts/check.py compares the app with the
oracle and with this truth.
"""
import json
import os
import pathlib
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

LOFTS = ["L1", "L2", "L3", "L4"]
BIRDS = {f"UA-26-{i:04d}": LOFTS[(i - 1) // 3] for i in range(1, 13)}  # 3 birds per loft
EPOCH_2000 = datetime(2000, 1, 1, tzinfo=timezone.utc)
SEASON_DAYS = [datetime(2026, 5, 2, 7, tzinfo=timezone.utc), datetime(2026, 5, 9, 7, tzinfo=timezone.utc),
               datetime(2026, 5, 16, 7, tzinfo=timezone.utc)]


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tid(loft, mode):
    return loft if mode == "loft" else "T-" + loft[1:]


def speed_str(distance, flight_seconds):
    s = Decimal(str(distance)) * 60 / Decimal(flight_seconds)
    return str(s.quantize(Decimal("0.01"), ROUND_HALF_UP))


class Timeline:
    """Physical events per loft in true time, plus each timer's clock state."""

    def __init__(self):
        self.items = []  # (true_dt, order, loft, kind, data)
        self.n = 0

    def add(self, when, loft, kind, **data):
        self.n += 1
        self.items.append((when, self.n, loft, kind, data))

    def timer_events(self, mode, seq_base=0, clock_resets=None):
        """Turn physical items into timer events with seq and timer clocks.

        clock_resets: {loft: [power_on true datetimes]} decides what the clock shows.
        """
        out = {}
        per_loft = {}
        for it in sorted(self.items, key=lambda x: (x[0], x[1])):
            per_loft.setdefault(it[2], []).append(it)
        for loft, items in per_loft.items():
            seq = seq_base
            last_reset = None
            for when, order, _, kind, data in items:
                seq += 1
                if kind == "power_on":
                    last_reset = when
                clock = when if last_reset is None else EPOCH_2000 + (when - last_reset)
                ev = {"type": kind, "timer_id": tid(loft, mode), "seq": seq, "clock": iso(clock)}
                if kind == "arrival":
                    ev.update(race_id=data["race_id"], ring=data["ring"])
                if kind == "clock_check":
                    ev["true_time"] = iso(when)
                out[order] = (when, ev, data)
        return out


def generate_season(seed=2026, timer_mode="loft"):
    rng = random.Random(seed)
    tl = Timeline()
    races, truth_races, faults = [], {}, set()
    special = {}  # order -> tag for delivery faults
    worn = {r: r for r in BIRDS}  # physical ring each bird wears now

    for ri, release in enumerate(SEASON_DAYS):
        race_id = f"2026-R{ri + 1:02d}"
        distances = {lo: rng.randint(40_000, 120_000) for lo in LOFTS}
        if ri == 1:
            distances["L3"] = rng.randint(40_000, 120_000) + 0.5  # non-integer distance (exact in binary)
        omitted = {0: "UA-26-0012", 1: "UA-26-0006", 2: "UA-26-0003"}[ri]
        # ring changes happen between races: entries use the ring at entry time
        if ri == 1:
            worn["UA-26-0005"] = "UA-26-0105"  # replaced after entry, notice sent late
        entry_ring = {b: (b if ri < 2 else {"UA-26-0005": "UA-26-0105"}.get(b, b)) for b in BIRDS}
        if ri == 2:
            worn["UA-26-0005"] = "UA-26-0205"  # chain 0005 -> 0105 -> 0205
            worn["UA-26-0009"] = "UA-26-0309"  # notice never sent
        entries = [{"ring": entry_ring[b], "loft_id": lo} for b, lo in BIRDS.items() if b != omitted]
        races.append({"type": "race", "race_id": race_id, "release_at": iso(release),
                      "entries": entries, "distances_m": dict(distances)})
        tr = {"true_speeds": {}, "unknowable": []}
        truth_races[race_id] = tr

        lost = "UA-26-0001" if ri == 1 else None
        neighbour_bird = rng.choice([b for b in BIRDS if b not in (lost, omitted)])
        for b, home in BIRDS.items():
            ring = worn[b]
            if b == lost:
                faults.add("lost_bird")
                continue
            speed = rng.uniform(900, 1500)
            flight = int(float(distances[home]) / speed * 60)
            home_at = release + timedelta(seconds=flight)
            if b == omitted:
                tl.add(home_at, home, "arrival", race_id=race_id, ring=ring)
                faults.add("unentered_birds")
                continue
            if b == neighbour_bird:
                nb = LOFTS[(LOFTS.index(home) + 1) % 4]
                tl.add(home_at - timedelta(minutes=rng.randint(3, 9)), nb, "arrival", race_id=race_id, ring=ring)
                faults.add("neighbour_visits")
            if ri == 0 and b == "UA-26-0004":
                tl.add(release, home, "arrival", race_id=race_id, ring=ring)
                faults.add("entry_exactly_at_release")
            if ri == 1 and b == "UA-26-0010":
                tl.add(release - timedelta(minutes=40), home, "arrival", race_id=race_id, ring=ring)
                faults.add("pre_release_entries")
            tl.add(home_at, home, "arrival", race_id=race_id, ring=ring)
            if rng.random() < 0.3:
                tl.add(home_at + timedelta(minutes=rng.randint(2, 30)), home, "arrival", race_id=race_id, ring=ring)
                faults.add("repeat_entries")
            tr["true_speeds"][entry_ring[b]] = speed_str(distances[home], flight)

        if ri == 0:  # L2 loses power mid-race; the judge's check is delivered last
            tl.add(release + timedelta(minutes=50), "L2", "power_on")
            tl.add(release + timedelta(hours=3), "L2", "clock_check", tag="late_check")
            faults.add("late_clock_check")
        if ri == 1:  # L3 resets its clock 10 minutes before release: the audit must flag it
            tl.add(release - timedelta(minutes=10), "L3", "power_on")
            tl.add(release + timedelta(hours=4), "L3", "clock_check")
            faults.add("tampered_power_on_near_release")
        if ri == 2:  # L4 loses power after release and is never checked
            tl.add(release + timedelta(minutes=5), "L4", "power_on")
            faults.add("never_checked_power_on")
            tr["unknowable"] += [entry_ring[b] for b, lo in BIRDS.items() if lo == "L4" and b != omitted]
            tr["unknowable"].append(entry_ring["UA-26-0009"])
            faults.update({"ring_chain", "unsent_ring_replaced"})

    timer = tl.timer_events(timer_mode)
    # ---- delivery: base order by true time (race events 2 h before release), then faults
    rings = [(SEASON_DAYS[1] - timedelta(hours=1), {"type": "ring_replaced", "old_ring": "UA-26-0005",
                                                     "new_ring": "UA-26-0105"}, "late_ring"),
             (SEASON_DAYS[2] - timedelta(hours=3), {"type": "ring_replaced", "old_ring": "UA-26-0105",
                                                     "new_ring": "UA-26-0205"}, None)]
    base = [(SEASON_DAYS[i] - timedelta(hours=2), r, "race3" if i == 2 else None) for i, r in enumerate(races)]
    base += [(when, ev, data.get("tag")) for when, ev, data in timer.values()]
    base += rings
    base.sort(key=lambda x: x[0])

    late, silent, normal = [], [], []
    burst_timer = tid("L1", timer_mode)
    r1_end = SEASON_DAYS[0] + timedelta(hours=12)
    for when, ev, tag in base:
        if tag in ("late_check", "late_ring"):
            late.append(ev)
        elif ev.get("timer_id") == burst_timer and when < r1_end:
            silent.append(ev)
        else:
            normal.append(ev)
    faults.update({"silent_timer_burst", "late_ring_replaced"})

    # race 3 announced after some of its arrivals
    r3 = next(e for e in normal if e.get("type") == "race" and e["race_id"] == "2026-R03")
    normal.remove(r3)
    first_r3 = next(i for i, e in enumerate(normal) if e.get("race_id") == "2026-R03" and e["type"] == "arrival")
    normal.insert(first_r3 + 3, r3)
    faults.add("race_after_arrivals")

    # shuffle inside windows of 12 events
    shuffled = []
    for i in range(0, len(normal), 12):
        w = normal[i:i + 12]
        rng.shuffle(w)
        shuffled += w
    faults.add("shuffled")
    send = shuffled + silent + late

    # retries: ~15% of events are sent again later
    for ev in rng.sample(send, k=len(send) * 15 // 100):
        pos = rng.randint(send.index(ev) + 1, len(send))
        send.insert(pos, dict(ev))
    faults.add("duplicates")

    # one conflicting re-send of an irrelevant repeat entry on L2, appended last
    l2 = [e for e in send if e.get("timer_id") == tid("L2", timer_mode) and e["type"] == "arrival"]
    victim = l2[-1]
    send.append(dict(victim, ring="UA-26-9999"))
    faults.add("conflicting_duplicate")

    flags = {tid("L2", timer_mode): ["conflicting_duplicate"],
             tid("L3", timer_mode): ["power_on_near_release"],
             tid("L4", timer_mode): ["unchecked_segment_with_arrivals"]}
    return {"send_order": send, "truth": {"seed": seed, "timer_mode": timer_mode, "faults": sorted(faults),
                                          "races": truth_races, "expected_flags": flags}}


def generate_live_race(seed=2026, index=0, timer_mode="loft"):
    """One more race after the season. Each race day starts with a reset and a judge's check."""
    rng = random.Random(f"{seed}-live-{index}")
    release = datetime(2026, 5, 23, 7, tzinfo=timezone.utc) + timedelta(days=7 * index)
    race_id = f"2026-L{index + 1:03d}"
    current = {b: b for b in BIRDS}
    current.update({"UA-26-0005": "UA-26-0205", "UA-26-0009": "UA-26-0309"})
    tl = Timeline()
    distances = {lo: rng.randint(40_000, 120_000) for lo in LOFTS}
    entered = [b for b in BIRDS if int(b[-2:]) % 3 != 0]  # 2 birds per loft
    truth = {}
    for lo in LOFTS:
        tl.add(release - timedelta(hours=2), lo, "power_on")
        tl.add(release - timedelta(hours=1), lo, "clock_check")
    for b in entered:
        home = BIRDS[b]
        flight = int(distances[home] / rng.uniform(900, 1500) * 60)
        tl.add(release + timedelta(seconds=flight), home, "arrival", race_id=race_id, ring=current[b])
        truth[current[b]] = speed_str(distances[home], flight)
    events = [{"type": "race", "race_id": race_id, "release_at": iso(release),
               "entries": [{"ring": current[b], "loft_id": BIRDS[b]} for b in entered], "distances_m": distances}]
    events += [ev for _, ev, _ in sorted(tl.timer_events(timer_mode, seq_base=10_000 * (index + 1)).values(),
                                         key=lambda x: x[0])]
    events.append(dict(events[-1]))  # a retry
    return {"race_id": race_id, "events": events, "true_speeds": truth, "unknowable": []}


# ------------------------------------------------------------------ sending

def post(url, ev, attempts=30):
    data = json.dumps(ev).encode()
    for i in range(attempts):
        try:
            req = urllib.request.Request(url + "/events", data, {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                if 200 <= r.status < 300:
                    return
        except urllib.error.HTTPError as e:
            if e.code < 500:
                print(f"rejected {e.code}: {ev}", flush=True)
                return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(min(2 ** i * 0.2, 5))
    raise SystemExit(f"app unreachable, gave up on {ev}")


def write_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1))
    tmp.replace(path)


def main():
    url = os.environ.get("APP_URL", "http://app:8000")
    seed = int(os.environ.get("SEED", "2026"))
    mode = os.environ.get("TIMER_MODE", "loft")
    delay = float(os.environ.get("SEND_DELAY", "0.02"))
    interval = float(os.environ.get("LIVE_INTERVAL", "60"))
    live_max = int(os.environ.get("LIVE_RACES", "1000"))
    shared = pathlib.Path(os.environ.get("SHARED_DIR", "/shared"))
    shared.mkdir(parents=True, exist_ok=True)

    season = generate_season(seed, mode)
    truth = dict(season["truth"], season_complete=False, complete_races=[])
    write_json(shared / "truth.json", truth)
    sent = []
    print(f"sending season: {len(season['send_order'])} events (seed {seed}, timers {mode})", flush=True)
    for ev in season["send_order"]:
        post(url, ev)
        sent.append(ev)
        time.sleep(delay)
    write_json(shared / "sent.json", sent)
    truth.update(season_complete=True, complete_races=sorted(truth["races"]))
    write_json(shared / "truth.json", truth)
    print("season sent; live races every", interval, "s", flush=True)

    for i in range(live_max):
        time.sleep(interval)
        lr = generate_live_race(seed, i, mode)
        for ev in lr["events"]:
            post(url, ev)
            sent.append(ev)
            time.sleep(delay)
        write_json(shared / "sent.json", sent)
        truth["races"][lr["race_id"]] = {"true_speeds": lr["true_speeds"], "unknowable": lr["unknowable"]}
        truth["complete_races"].append(lr["race_id"])
        write_json(shared / "truth.json", truth)
        print("live race sent:", lr["race_id"], flush=True)


if __name__ == "__main__":
    sys.exit(main())

==== scripts/check.py ====
"""Runs inside the app container (scripts/check.sh). Spec OPS-3.

1. Implementation: GET /races/{id}/results equals docs/arena/oracle.py run on the exact events the
   simulator sent (in the same order).
2. Rules: every published speed equals the simulator's true speed; a bird may be missing only if
   the simulator marked it unknowable.
3. Dispute: the deliberately broken timers carry the expected clock-audit flags.
"""
import json
import pathlib
import sys
import time
import urllib.request
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "docs" / "arena"))
import oracle  # noqa: E402

APP = "http://localhost:8000"
SHARED = pathlib.Path("/shared")


def get(path):
    with urllib.request.urlopen(APP + path, timeout=30) as r:
        return json.loads(r.read())


def main():
    deadline = time.time() + 300
    while True:
        try:
            truth = json.loads((SHARED / "truth.json").read_text())
            if truth.get("season_complete"):
                break
        except (FileNotFoundError, ValueError):
            pass
        if time.time() > deadline:
            sys.exit("simulator has not finished sending the season (waited 300 s)")
        print("waiting for the simulator to finish the season...", flush=True)
        time.sleep(5)
    sent = json.loads((SHARED / "sent.json").read_text())
    failures, rows = [], []
    for race_id in truth["complete_races"]:
        tr = truth["races"][race_id]
        app = get(f"/races/{race_id}/results")
        orc = oracle.results(sent, race_id)
        same = app == orc
        if not same:
            failures.append(f"{race_id}: app {app} != oracle {orc}")
        published = {r["ring"]: r["speed_m_per_min"] for r in app}
        wrong = [r for r, v in published.items()
                 if r not in tr["true_speeds"] or Decimal(str(v)) != Decimal(tr["true_speeds"][r])]
        missing = [r for r in tr["true_speeds"] if r not in published and r not in tr["unknowable"]]
        if wrong:
            failures.append(f"{race_id}: published speed differs from truth for {wrong}")
        if missing:
            failures.append(f"{race_id}: knowable birds missing {missing}")
        rows.append((race_id, len(published), len(tr["true_speeds"]), len(tr["unknowable"]), same, not wrong and not missing))
    for timer, codes in truth["expected_flags"].items():
        got = {f["code"] for f in get(f"/timers/{timer}/clock-audit")["flags"]}
        ok = set(codes) <= got
        rows.append((f"audit {timer}", ",".join(codes), "", "", ok, ok))
        if not ok:
            failures.append(f"audit {timer}: expected {codes}, got {sorted(got)}")

    print(f"{'race / check':22} {'published':>9} {'true':>5} {'unknowable':>10}  =oracle  =truth")
    for r in rows:
        print(f"{r[0]:22} {str(r[1]):>9} {str(r[2]):>5} {str(r[3]):>10}  {'ok' if r[4] else 'FAIL':7} {'ok' if r[5] else 'FAIL'}")
    print(f"\nevents sent by simulator: {len(sent)}; races checked: {len(truth['complete_races'])}; "
          f"faults injected: {', '.join(truth['faults'])}")
    if failures:
        print("\nFAILED:\n  " + "\n  ".join(failures))
        sys.exit(1)
    print("\nALL CHECKS PASSED")


if __name__ == "__main__":
    main()

==== compose.yaml ====
# docker compose up --build   -> db + app (http://localhost:8000) + simulator
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_USER: pigeon
      POSTGRES_PASSWORD: pigeon   # local-only default, not a secret
      POSTGRES_DB: pigeon
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U pigeon -d pigeon"]
      interval: 2s
      timeout: 3s
      retries: 30

  app:
    build: .
    environment:
      DATABASE_URL: postgresql://pigeon:pigeon@db:5432/pigeon
      TEST_DATABASE_URL: postgresql://pigeon:pigeon@db:5432/pigeon_test
    ports:
      - "${APP_PORT:-8000}:8000"   # APP_PORT=8001 if 8000 is busy
    volumes:
      - shared:/shared:ro
    depends_on:
      db:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=3)"]
      interval: 3s
      timeout: 5s
      retries: 30

  simulator:
    build: .
    command: ["python", "-m", "simulator.sim"]
    environment:
      APP_URL: http://app:8000
      SEED: "2026"
      TIMER_MODE: ${TIMER_MODE:-loft}   # "prefixed": timer ids T-1.. differ from loft ids
      LIVE_INTERVAL: "60"
    volumes:
      - shared:/shared
    depends_on:
      app:
        condition: service_healthy
    restart: on-failure

volumes:
  pgdata:
  shared:

==== Dockerfile ====
# One image for the app, the simulator and the tests. Multi-arch base (amd64 + arm64).
FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONPATH=/srv PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
