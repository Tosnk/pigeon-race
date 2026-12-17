# Звіт для рецензента

Усе нижче або запущено й перевірено (з числами), або прямо позначено як «не перевірено».

## 1. Що робить застосунок і як його запустити (≈10 хвилин)

Клуб надсилає подію `race`, таймери голубʼятень надсилають `arrival`, `power_on` і `clock_check`, власники надсилають `ring_replaced`. Застосунок зберігає кожну подію один раз і на `GET /races/{race_id}/results` щоразу перераховує результати з усього журналу:
- корекція годинника після вимкнення світла;
- заміни кілець;
- перший захід у свою голубʼятню після випуску;
- швидкість у м/хв, округлена до 2 знаків.

Закрита суперечка: «чия голубʼятня мухлює з часом» (`GET /clock-audit`, `GET /timers/{id}/clock-audit`).

```bash
docker compose up -d --build
```
```bash
docker compose run --rm app pytest -q
```
```bash
scripts/check.sh
```
```bash
scripts/persistence.sh
```

Якщо порт 8000 зайнятий, додайте `APP_PORT=8001` перед командами. Скрипти звертаються до застосунку всередині контейнера, тож хостовий порт їм не важливий. Весь цикл рецензента (клон → збірка → тести → перевірка → перезапуск) автоматизовано в `scripts/verify_clean_clone.sh`.

## 2. Підходи

1. **Арена агентів для неоднозначних місць протоколу** ([`docs/arena/`](docs/arena/)). Шість питань мали варіанти відповіді й вимагали сценарій-доказ. Відповідали 120 відповідей DeepSeek і 7 GLM (інша родина моделей). Спірні під-питання пішли на суддів (5 DeepSeek + 1 GLM), документ пройшов червону команду (13 рецензій DeepSeek з 20). Результат: [`docs/architecture.md`](docs/architecture.md) з рішеннями D1–D6 і списком припущень.
2. **Spec-driven development.** [`docs/spec.md`](docs/spec.md) виведено з архітектури: 40 вимог з ID у 8 групах. Спершу ми закомітили тести (коміт `test: spec-derived tests…`), а код лише після них. Назва кожного тесту починається з ID вимоги, а `tests/test_traceability.py` падає, якщо вимога лишилась без тесту.
3. **Тестування через оракул.** [`docs/arena/oracle.py`](docs/arena/oracle.py) це маленька, повільна й очевидна реалізація правил, написана до коду застосунку. На ній перевірено:
   - 46 фікстур (40 сценаріїв від воркерів + 6 ручних). Очікувані значення пораховані оракулом і переглянуті вручну; 3 відповіді воркерів виявились хибними;
   - сам застосунок (`app/core.py`), на кожній фікстурі;
   - працюючий стек через `check.sh`, на подіях симулятора.
4. **Незалежна «істина».** Симулятор правил не знає. Він знає лише, коли який птах фізично зайшов у яку голубʼятню. `check.sh` перевіряє, що кожна опублікована швидкість дорівнює істинній, а відсутній птах буває лише там, де симулятор свідомо зробив час непізнаваним. Тож спільну помилку оракула й застосунку це теж зловить.

## 3. Стек і чому

Python 3.12 + FastAPI + PostgreSQL 16 + psycopg 3, без ORM; pytest; один образ `python:3.12-slim` для застосунку, симулятора й тестів. Обґрунтування в [`docs/architecture.md` §4](docs/architecture.md#4-стек). Коротко:
- точна арифметика з коробки (`Fraction`, `Decimal`);
- ядро стало портом уже написаного оракула;
- ідемпотентність дає унікальний індекс у Postgres;
- нудні мультиархітектурні образи.

## 4. Техніки й інструменти, хто що робив

| Хто | Що робив |
|---|---|
| Nikita | Поставив мету, затвердив план арени, бюджет і цей етап (через сесію-оркестратор). Код ще не рецензував (див. §7). |
| Claude Code (модель Claude Opus 5.5), одна сесія | Провела арену (промпти, запуски, підрахунок, судді, червона команда), написала оракул, `architecture.md`, `spec.md`, тести, код, симулятор, скрипти перевірки й цей звіт, і запустила всі перевірки. |
| Swarm-воркери, `deepseek-v4.1-flash` (212 запусків) | Незалежні відповіді на питання, судді, 40 сценаріїв збоїв, червона команда документа. Їхні відповіді ми не приймали на віру: сценарії перераховано оракулом, рішення ухвалено з обґрунтуванням. |
| Swarm-воркери, `glm-5.3-flash` (10 запусків) | Перехресна перевірка іншою родиною моделей і один суддя. |

Інструменти: swarm MCP (гостьовий доступ ментора, через `docs/arena/arena.py`), Docker Compose, pytest. Інструкції для агентів лежать в [`AGENTS.md`](AGENTS.md) і [`CLAUDE.md`](CLAUDE.md), скрипти, якими ми справді користувались, у `scripts/` і `docs/arena/`.

## 5. Ключові рішення

Повністю в [`docs/architecture.md` §3](docs/architecture.md#3-рішення-decision-records):
- **D1, годинник.** Точки перевірки в сегментах між `power_on`. Час без перевірки або між суперечливими перевірками невідомий, і такий птах не публікується.
- **D2, таймер → голубʼятня.** `timer_id = loft_id`. Інакше відповідність виводиться один-до-одного, і нічия не вгадується.
- **D3, кільця.** Неорієнтований граф замін, розвʼязується під час запиту.
- **D4, дублікати.** Журнал подій, перша копія виграє, повтор і конфлікт отримують 2xx, конфлікт іде в аудит.
- **D5, прибуття.** Строго після випуску, лише своя голубʼятня, ROUND_HALF_UP, сортування за точною швидкістю.
- **D6, суперечка.** Аудит годинників плюс симулятор зі збоями.

## 6. Що перевірено (реальні результати)

| Перевірка | Де | Результат |
|---|---|---|
| `pytest` у контейнері з Postgres | arm64 (Apple Silicon), Docker 29.6 | **117 passed, 2 skipped**. Обидва пропуски свідомі: фікстури з конфліктними копіями, де «перша копія виграє» за визначенням залежить від порядку (ING-2) |
| з них API-тести на справжній БД | те саме | 13 passed |
| `scripts/check.sh`, `TIMER_MODE=loft` | живий стек | 3 гонки сезону + 1 «жива»: застосунок = оракул, швидкості = істина, 3 очікувані прапорці аудиту на місці. **ALL CHECKS PASSED** |
| `scripts/check.sh`, `TIMER_MODE=prefixed` (`T-1` проти `L1`) | живий стек, чистий том | 3 гонки, 3 прапорці. **ALL CHECKS PASSED** |
| `scripts/persistence.sh` | живий стек | `down` → `up` лише `db` і `app` (без симулятора) → 4 гонки до і 4 після, змін 0. **PERSISTENCE OK** |
| Властивість симулятора (оракул = ядро, опубліковане = істина) | pytest | сіди 1, 42, 2026 × обидва режими ID |
| Збірка під amd64 | `docker buildx --platform linux/amd64` (емуляція QEMU на arm64) | образ збирається, `platform.machine() = x86_64`, **104 passed, 3 skipped** (без БД, тож модуль API-тестів пропущено) |
| Базові образи мультиархітектурні | `docker buildx imagetools inspect` | `python:3.12-slim` і `postgres:16`: linux/amd64 + linux/arm64 |
| Чистий клон з GitHub | `scripts/verify_clean_clone.sh` | клон `https://github.com/Tosnk/pigeon-race` у нову папку → `up --build` → pytest **117 passed, 2 skipped** → `check.sh` **ALL CHECKS PASSED** → `persistence.sh` **OK** (3 гонки, 0 змін) → `check.sh` знову **OK**. 45 с, але кеш шарів Docker на цій машині вже був теплий; на чистій машині додайте час завантаження образів і `pip install` (кілька хвилин) |

**Не перевірено:**
- повний стек на справжній amd64-машині (лише збірка й тести без БД під емуляцією);
- реальний сценарій грейдера (його в нас немає; перевірено наші 46 фікстур і симулятор);
- навантаження і продуктивність на великих даних;
- Windows-хост.

### Трасування

Генерується `python3 scripts/trace.py`. Тести на живому стеку позначено окремо.

| Вимога | Тести | Живий стек |
|---|---|---|
| API-1 | `test_api.py::test_api1_post_returns_status` |  |
| API-2 | `test_api.py::test_api2_invalid_events_are_422_and_not_stored` |  |
| API-3 | `test_api.py::test_api3_results_format_404_and_empty` |  |
| API-4 | `test_api.py::test_api4_health` |  |
| API-5 | `test_api.py::test_api5_audit_endpoints`<br>`test_audit.py::test_api5_summary_flagged_first` |  |
| API-6 | `test_api.py::test_api6_races_list` |  |
| ING-1 | `test_api.py::test_ing1_duplicate_is_200_and_stored_once`<br>`test_core.py::test_ing1_dedupe_keys` |  |
| ING-2 | `test_api.py::test_ing2_conflict_is_200_logged_and_ignored`<br>`test_core.py::test_ing2_first_copy_wins_on_conflict` |  |
| ING-3 | `test_api.py::test_ing3_swapped_ring_replaced_is_duplicate`<br>`test_core.py::test_ing3_ring_replaced_swapped_is_same_key` |  |
| ING-4 | `test_api.py::test_ing4_arrival_before_race`<br>`test_core.py::test_ing4_arrival_before_race_counts_once_race_arrives` |  |
| ING-5 | `test_api.py::test_ing5_numeric_ids_and_decimal_distance`<br>`test_core.py::test_ing5_parse_ts_exact_fraction_and_offsets`<br>`test_core.py::test_ing5_decimal_distance_is_not_float` |  |
| ING-6 | `test_api.py::test_ing6_events_survive_a_new_app_instance`<br>`test_ops.py::test_ing6_named_volume_for_db` | scripts/persistence.sh (live) |
| CLK-1 | `test_core.py::test_clk1_segment0_uses_raw_clock` |  |
| CLK-2 | `test_core.py::test_clk2_check_corrects_whole_segment_before_and_after` |  |
| CLK-3 | `test_api.py::test_clk3_late_check_changes_later_read`<br>`test_core.py::test_clk3_unchecked_reset_segment_is_unknown_until_check_arrives`<br>`test_core.py::test_clk3_check_does_not_cross_a_later_power_on` |  |
| CLK-4 | `test_core.py::test_clk4_disagreeing_checks_make_middle_unknown` |  |
| CLK-5 | `test_core.py::test_clk5_nonzero_check_in_segment0_then_late_power_on`<br>`test_core.py::test_clk5_after_nonzero_check_uses_its_offset` |  |
| MAP-1 | `test_core.py::test_map1_identity_mapping` |  |
| MAP-2 | `test_core.py::test_map2_inferred_mapping_when_ids_differ`<br>`test_core.py::test_map2_tie_is_not_guessed`<br>`test_core.py::test_map2_large_inference_is_fast` |  |
| MAP-3 | `test_core.py::test_map3_neighbour_visit_not_counted` |  |
| RNG-1 | `test_core.py::test_rng1_chain_in_any_order_and_late`<br>`test_core.py::test_rng1_reverse_direction_link` |  |
| RNG-2 | `test_core.py::test_rng2_component_with_two_entries_is_ambiguous` |  |
| RNG-3 | `test_core.py::test_rng3_unknown_ring_ignored` |  |
| ARR-1 | `test_core.py::test_arr1_strictly_after_release_and_first_only` |  |
| ARR-2 | `test_core.py::test_arr2_unknown_first_blocks_bird`<br>`test_core.py::test_arr2_later_known_event_proves_unknown_was_pre_release` |  |
| ARR-3 | `test_core.py::test_arr3_other_race_id_unentered_and_missing_distance`<br>`test_core.py::test_arr3_unknown_race_is_none` |  |
| ARR-4 | `test_core.py::test_arr4_half_up_rounding_and_exact_division` |  |
| ARR-5 | `test_core.py::test_arr5_sort_by_exact_speed_then_ring` |  |
| ARR-6 | `test_core.py::test_arr6_order_and_exact_duplicates_do_not_matter` |  |
| ARR-7 | `test_core.py::test_arr7_fixture_matches_expected_and_oracle`<br>`test_core.py::test_arr7_fixture_count` |  |
| AUD-1 | `test_audit.py::test_aud1_segments_and_status`<br>`test_audit.py::test_aud1_inconsistent_and_implicit_reset` |  |
| AUD-2 | `test_audit.py::test_aud2_flags`<br>`test_audit.py::test_aud2_clean_timer_has_no_flags` |  |
| SIM-1 | `test_simulator.py::test_sim1_deterministic_for_a_seed` |  |
| SIM-2 | `test_simulator.py::test_sim2_injects_the_listed_faults` |  |
| SIM-3 | `test_simulator.py::test_sim3_truth_property_and_oracle_agreement` |  |
| SIM-4 | `test_simulator.py::test_sim4_live_races_are_deterministic_and_new` |  |
| OPS-1 | `test_ops.py::test_ops1_three_services_with_health_gates` | scripts/check.sh (live) |
| OPS-2 | `test_ops.py::test_ops2_free_multiarch_base_images_pinned_by_tag` |  |
| OPS-3 | `test_ops.py::test_ops3_check_script_exists_and_uses_oracle` | scripts/check.sh (live) |
| OPS-4 | `test_ops.py::test_ops4_persistence_script_restarts_stack` | scripts/persistence.sh (live) |

## 7. Чого бракує і відомі обмеження

- **Людського рев'ю коду ще не було.** Код написав агент, перевірки автоматичні.
- **HTML-інтерфейсу немає** (бонус за лінією відрізу). Є `/docs` (OpenAPI), `/races` і аудит у JSON.
- **CI (GitHub Actions на amd64) не налаштовано.** amd64 перевірено лише емуляцією.
- **Перерахунок усього журналу на кожен `GET`.** Для сезону клубу (сотні подій) це мілісекунди; для великих обсягів потрібен кеш за останнім `id` події.
- **Виведення таймерів (D2) може помилитися**, якщо домашнє прибуття має невідомий час, а візит до сусіда відомий. Це діє лише тоді, коли `timer_id ≠ loft_id`.
- **Конфліктна копія події не застосовується ніколи**, навіть якщо це було справжнє виправлення: протокол не має версій. Видно в аудиті (`conflicting_duplicate`).
- **`check.sh` перевіряє лише сценарії нашого симулятора.** Інтерпретація протоколу грейдером може відрізнятися в місцях, перелічених як припущення A1–A12 в `architecture.md`.
- **Пароль БД `pigeon` у `compose.yaml`** це локальне значення за замовчуванням, а не секрет.

## 8. Витрачений час (чесно)

За мітками часу комітів і системним годинником (локальний час, 17–18 грудня 2026):

| Етап | Від | До | Тривалість |
|---|---|---|---|
| Арена, оракул, архітектура, червона команда | ~23:10 (читання брифу й підготовка до першого коміту о 23:18) | 23:45 | ≈ 35 хв |
| Пауза: очікування наступного завдання | 23:45 | 00:37 | не враховано |
| Специфікація, тести, код, симулятор, Docker, перевірки, звіт | 00:37 | ~00:58 | ≈ 21 хв |

Це час роботи агента. Час Nikita на постановку задачі, бриф і оркестрацію в інших сесіях тут не виміряно. Значна частина «роботи» це очікування воркерів: GLM брав ~5 хв на задачу. Укладаємось у 4-годинний орієнтир за часом агента, але не стверджуємо, що людина витратила менше 4 годин.

## 9. Запуски й токени

Детально в [`docs/arena/README.md`](docs/arena/README.md#фактичні-запуски-й-витрати).
- **Swarm:** 222 запуски воркерів, з них 201 з відповіддю. DeepSeek: ~330k вхідних, ~532k кешованих і ~1.10M вихідних токенів. GLM: ~44k вхідних і ~36k вихідних.
- **Вартість у доларах невідома:** API swarm повертає лише токени. Відомо лише жорстку межу: ліміти батчів у сумі 6.6 USD, жоден понад 1 USD, а денний ліміт гостя 10 USD не спрацював.
- **Токени самої сесії Claude Code** не вимірювались і в цьому звіті не наводяться.
