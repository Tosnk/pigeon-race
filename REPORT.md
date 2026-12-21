# Звіт для рецензента

Усе нижче або запущено й перевірено (з числами), або прямо позначено як «не перевірено». Помилки, які ми самі знайшли, теж описано.

## 1. Коротко

- **Що це:** сезонний застосунок клубу. Приймає події за протоколом, рахує результати перегонів і закриває одну суперечку: чия голубʼятня мухлює з часом.
- **Як запустити:** `docker compose up` або подвійний клік по `start.command` / `start.bat` ([README](README.md)).
- **Як перевірити:** `scripts/verify.sh`. Останній рядок: `VERIFY OK`.
- **Стан:** усі обовʼязкові вимоги виконано. Прогалини й припущення наведено в §7.

## 2. Обовʼязкові вимоги

| Вимога завдання | Як виконано | Доказ |
|---|---|---|
| `docker compose up` піднімає застосунок, окрему БД і симулятор | три сервіси, кожен чекає готовності попереднього | `verify.sh`, крок 1 |
| Симулятор надсилає події, поки застосунок працює | сезон із 63 подій зі збоями, далі нова гонка щохвилини без обмеження | крок 3; перезапуск симулятора перевірено окремо |
| `POST /events`, `GET /races/{id}/results` за протоколом | FastAPI, правила в `app/core.py` | 138 тестів, 47 сценаріїв через HTTP |
| Дані переживають `down` і `up` | PostgreSQL на іменованому томі | крок 5: 50 гонок до і після, змін 0 |
| amd64 і arm64 | офіційні мультиархітектурні образи | GitHub Actions: повний `verify.sh` на `x86_64` і `aarch64` |
| Локально, безкоштовно, без ключів | лише `python:3.12-slim` і `postgres:16` | `compose.yaml`, `Dockerfile` |
| Інструкції для агентів, тести, скрипти перевірки | [`AGENTS.md`](AGENTS.md), `tests/`, `scripts/` | |

## 3. Як ми працювали

1. **Спершу суперечки, потім код.** Протокол лишає неоднозначні місця. Шість таких питань ми поставили незалежним моделям, спірне віддали моделям-суддям, а чернетку архітектури дали «червоній команді». Сирі відповіді лежать у [`docs/arena/`](docs/arena/).
2. **Рішення записано з причинами:** D1–D6 і припущення A1–A13 в [`docs/architecture.md`](docs/architecture.md).
3. **Вимога → тест → код.** У [`docs/spec.md`](docs/spec.md) 46 вимог з ID. Тести закомічено раніше за код і в першій версії, і у виправленнях.
4. **Застосунок не перевіряє сам себе.** Є окрема повільна еталонна реалізація ([`oracle.py`](docs/arena/oracle.py)) і фізична «істина» симулятора, який правил не знає.
5. **Правила, які не можна порушити,** зібрано в [конституції](docs/constitution.md).

| Хто | Що робив |
|---|---|
| Людина (Nikita) | Поставила мету, затвердила підхід і бюджет, вирішила повернутися до роботи для повної звірки з вимогами. Переглянула роботу за 30 хвилин; рецензії коду рядок за рядком не заявляємо. |
| Claude Code (Claude Opus 5.5) | Арена, архітектура, специфікація, тести, код, документи, запуск перевірок. |
| Окремий агент-рецензент (Claude Opus) | Незалежна рецензія за текстом завдання: 8 знахідок. |
| DeepSeek v4.1 Flash, 234 запуски | Відповіді на питання, судді, 40 сценаріїв, червона команда, 7 незалежних реалізацій. |
| GLM 5.3 Flash, 10 запусків | Перехресна думка іншої родини моделей. |

Відповіді моделей ми не приймали на віру. Більшість ми відхилили там, де аргумент був слабший, наприклад 18 з 20 голосів за `409` на конфліктну копію (D4).

## 4. Ключові рішення

- **D1, годинник.** Звірка судді виправляє весь відрізок між вимкненнями світла. Без звірки час невідомий, і птаха немає в результатах.
- **D2, таймер і голубʼятня.** Протокол не каже, де стоїть таймер. Вважаємо, що `timer_id = loft_id`. Якщо жоден не збігається, виводимо відповідність із даних, а нічию не вгадуємо.
- **D3, кільця.** Усі заміни утворюють граф, і порядок їх надходження не важливий.
- **D4, повтори.** Перша копія виграє, і будь-яка коректна подія отримує 2xx. Суперечливу копію видно в аудиті.
- **D5, прибуття.** Перший захід у свою голубʼятню строго після випуску. Арифметика точна, округлення лише в кінці.
- **D6, суперечка.** Аудит годинників, бо він спирається на найскладнішу частину правил.

**Стек:** Python 3.12, FastAPI, PostgreSQL 16, без ORM. Python дає точні дроби з коробки, FastAPI дає перевірку вводу й опис API, а унікальний індекс у PostgreSQL надійно відсіює повтори. Обсяг даних клубу малий, тому результат щоразу рахується з усього журналу. Так запізніла подія сама виправляє таблицю. Докладніше в [architecture.md §4](docs/architecture.md#4-стек).

## 5. Що ми зробили не так і виправили

Перша версія (18 грудня) проходила всі власні тести й усе одно мала серйозну помилку. Ось що показала повторна звірка 21 грудня.

| Помилка | Як знайшли | Що зробили |
|---|---|---|
| **Симулятор використовував звичайні ідентифікатори** (`L1`, `UA-26-0001`). Події чужого сценарію вважалися повторами: **45 із 46** сценаріїв давали хибний результат, якщо симулятор уже працював | надіслали чужий сценарій у працюючий застосунок | усі ідентифікатори симулятора починаються з `SIM-`; перевірка стала кроком 4 у `verify.sh` |
| Візит загубленого птаха до чужої голубʼятні міг стати першим місцем, поки його власний таймер мовчав | агент-рецензент | правило MAP-4, новий сценарій |
| Кільце, дослівно записане в `entries`, відкидалося, якщо було повʼязане з іншим записаним | 7 із 7 незалежних реалізацій і рецензент | змінено RNG-2; 5 очікуваних відповідей перераховано, причину записано в кожному файлі |
| Симулятор зупинявся після 1000 гонок (≈17 годин) | рецензент | обмеження прибрано, після перезапуску він продовжує |
| Деякі дивні рядки й величезні числа давали помилку 500 | власна перевірка, рецензент | тепер 422 |
| Після `start.sh` звичайна команда `docker compose` поверталася на зайнятий порт 8000 і ламала застосунок | проба запуску | обраний порт зберігається в `.env` |
| Аудит сповільнювався квадратично | замір | 1000 гонок: 2,58 с → 0,11 с |

**Чому тести цього не зловили.** Вони перевіряли правила окремо, а живий стек лише на даних нашого ж симулятора. Чужих даних поруч із симулятором не було ніде.

## 6. Що перевірено

| Перевірка | Результат |
|---|---|
| Тести в контейнері зі справжньою БД | **136 пройшли, 2 пропущено свідомо** (сценарії з суперечливими копіями, де порядок має значення за визначенням) |
| Застосунок проти еталона й істини симулятора | збіг у всіх гонках, 3 зіпсовані таймери позначено |
| Чужі сценарії через HTTP під час роботи симулятора | 47, хибних 0 |
| Дані після `down` і `up` | 50 гонок, змін 0 |
| Режим, де `timer_id ≠ loft_id` | повний `verify.sh` пройшов |
| Чистий клон з GitHub | `CLEAN CLONE OK` |
| GitHub Actions, справжні amd64 і arm64 | повний `verify.sh` пройшов на обох |
| `start.sh`, `start.command` на macOS із зайнятим портом 8000 | застосунок сам перейшов на 8001 |
| Швидкість, лише розрахунок у памʼяті, без БД і HTTP | 18 тис. подій: результати 0,07 с, аудит 0,11 с; 90 тис.: 0,37 с і 0,71 с |

**Незалежні реалізації.** Сім моделей написали розрахунок лише за текстом протоколу. До зміни правила кілець вони збігалися з нами на 22–27 із 46 сценаріїв, після неї збігаються на 26–31 із 47. Більшість розбіжностей спільні для всіх сімох: візити до сусідів, прибуття з невідомим часом, округлення рівно половини сотої. У цих місцях ми свідомо лишилися при своєму, бо завдання говорить про **свою** голубʼятню і **перший** захід. Це водночас показує, де чужі «відомі відповіді» можуть відрізнятися від наших. Відтворити: [`compare_blind.py`](docs/arena/compare_blind.py).

**Не перевірено:**
- сценарій рецензента, бо його в нас немає;
- `start.bat` на справжньому Windows;
- попередження macOS для завантаженого ZIP: файл запускали з локальної копії;
- робота впродовж тижнів і одночасне навантаження.

## 7. Чого бракує і відомі обмеження

- **Перегляд людиною тривав 30 хвилин.** Це не рецензія коду рядок за рядком.
- **Один сценарій на одну базу.** Другий сценарій із тими самими `race_id` або `timer_id` + `seq` вважається повтором. Перед ним потрібно `docker compose down -v`.
- **Помилкову подію не можна виправити.** Протокол не має версій, тож перша копія лишається назавжди.
- **Якщо `timer_id ≠ loft_id`,** виведення може помилитися, коли домашній захід має невідомий час, а візит до сусіда відомий.
- **Інколи ми обережніші, ніж треба:** прибуття в незвіреному відрізку інколи можна довести як раннє за тривалістю на годиннику. Ми цього не робимо, і птах лишається без результату.
- **Результат рахується з усього журналу.** Для клубу цього досить. Але симулятор додає 1440 гонок на добу, тож за тижні безперервної роботи сторінка сповільниться.
- **Немає** входу за паролем, погоди й рейтингу надійності.

## 8. Витрачений час

За мітками комітів і системним годинником, місцевий час:

| Етап | Коли | Тривалість |
|---|---|---|
| Арена й архітектура | 17 грудня, ~23:10–23:45 | ≈ 35 хв |
| Специфікація, тести, код, перевірки | 18 грудня, 00:37–00:59 | ≈ 22 хв |
| Повторна звірка, рецензія, виправлення, документи | 21 грудня, 17:57–~18:20 | ≈ 23 хв |
| Перегляд роботи людиною | зі слів Nikita | 30 хв |

**Разом близько 110 хвилин (1 год 50 хв)**, менше за ліміт у 4 години. Перші три рядки виміряно за комітами й годинником: це спільний час розробки, коли працював агент, а Nikita відповідає за постановку задач і рішення. Останній рядок записано зі слів Nikita, годинником його не міряли. Перерву в кілька днів між етапами не враховано.

## 9. Вартість моделей

| | Запусків | З відповіддю | Вартість |
|---|---|---|---|
| Арена, DeepSeek | 212 | 193 | 0,71 USD |
| Незалежні реалізації, DeepSeek | 12 | 7 | 0,11 USD |
| Рецензія коду, DeepSeek | 10 | **0** (усі вичерпали ліміт відповіді, тому код рецензував Claude) | 0,12 USD |
| GLM | 10 | 8 | 0 |

Разом **близько 0,94 USD**. Вартість арени взято з журналу шлюзу моделей, решту з відповіді API. Вартість самої сесії Claude Code не вимірювалась. Деталі в [`docs/arena/README.md`](docs/arena/README.md#фактичні-запуски-й-витрати).

## 10. Трасування

Генерує `python3 scripts/trace.py`. Кожна вимога має щонайменше один тест.

<details><summary>Таблиця «вимога → тести»</summary>

| Вимога | Тести | Живий стек |
|---|---|---|
| API-1 | `test_api.py::test_api1_post_returns_status` |  |
| API-2 | `test_api.py::test_api2_invalid_events_are_422_and_not_stored` |  |
| API-3 | `test_api.py::test_api3_results_format_404_and_empty`<br>`test_api.py::test_api3_ids_with_a_slash_are_reachable` |  |
| API-4 | `test_api.py::test_api4_health` |  |
| API-5 | `test_api.py::test_api5_audit_endpoints`<br>`test_audit.py::test_api5_summary_flagged_first` |  |
| API-6 | `test_api.py::test_api6_races_list` |  |
| API-7 | `test_api.py::test_api7_page_is_self_contained_and_explains_every_flag`<br>`test_api.py::test_api7_docs_examples_are_valid_events` |  |
| ING-1 | `test_api.py::test_ing1_duplicate_is_200_and_stored_once`<br>`test_core.py::test_ing1_dedupe_keys` |  |
| ING-2 | `test_api.py::test_ing2_conflict_is_200_logged_and_ignored`<br>`test_core.py::test_ing2_first_copy_wins_on_conflict` |  |
| ING-3 | `test_api.py::test_ing3_swapped_ring_replaced_is_duplicate`<br>`test_core.py::test_ing3_ring_replaced_swapped_is_same_key` |  |
| ING-4 | `test_api.py::test_ing4_arrival_before_race`<br>`test_core.py::test_ing4_arrival_before_race_counts_once_race_arrives` |  |
| ING-5 | `test_api.py::test_ing5_numeric_ids_and_decimal_distance`<br>`test_core.py::test_ing5_parse_ts_exact_fraction_and_offsets`<br>`test_core.py::test_ing5_decimal_distance_is_not_float`<br>`test_core.py::test_ing5_lenient_iso_forms` |  |
| ING-7 | `test_api.py::test_ing7_unstorable_text_is_422_not_500`<br>`test_api.py::test_ing7_extreme_values_are_422` |  |
| ING-6 | `test_api.py::test_ing6_events_survive_a_new_app_instance`<br>`test_ops.py::test_ing6_named_volume_for_db` | scripts/persistence.sh (live) |
| CLK-1 | `test_core.py::test_clk1_segment0_uses_raw_clock` |  |
| CLK-2 | `test_core.py::test_clk2_check_corrects_whole_segment_before_and_after` |  |
| CLK-3 | `test_api.py::test_clk3_late_check_changes_later_read`<br>`test_core.py::test_clk3_unchecked_reset_segment_is_unknown_until_check_arrives`<br>`test_core.py::test_clk3_check_does_not_cross_a_later_power_on` |  |
| CLK-4 | `test_core.py::test_clk4_disagreeing_checks_make_middle_unknown` |  |
| CLK-5 | `test_core.py::test_clk5_nonzero_check_in_segment0_then_late_power_on`<br>`test_core.py::test_clk5_after_nonzero_check_uses_its_offset` |  |
| MAP-1 | `test_core.py::test_map1_identity_mapping` |  |
| MAP-2 | `test_core.py::test_map2_inferred_mapping_when_ids_differ`<br>`test_core.py::test_map2_tie_is_not_guessed`<br>`test_core.py::test_map2_large_inference_is_fast`<br>`test_core.py::test_map2_evidence_from_other_races_breaks_a_tie` |  |
| MAP-4 | `test_core.py::test_map4_foreign_timer_is_never_home_when_ids_match` |  |
| MAP-3 | `test_core.py::test_map3_neighbour_visit_not_counted` |  |
| RNG-1 | `test_core.py::test_rng1_chain_in_any_order_and_late`<br>`test_core.py::test_rng1_reverse_direction_link` |  |
| RNG-2 | `test_core.py::test_rng2_component_with_two_entries_is_ambiguous`<br>`test_core.py::test_rng2_ring_literally_in_entries_wins` |  |
| RNG-3 | `test_core.py::test_rng3_unknown_ring_ignored` |  |
| ARR-1 | `test_core.py::test_arr1_strictly_after_release_and_first_only` |  |
| ARR-2 | `test_core.py::test_arr2_unknown_first_blocks_bird`<br>`test_core.py::test_arr2_later_known_event_proves_unknown_was_pre_release` |  |
| ARR-3 | `test_core.py::test_arr3_other_race_id_unentered_and_missing_distance`<br>`test_core.py::test_arr3_unknown_race_is_none` |  |
| ARR-4 | `test_core.py::test_arr4_half_up_rounding_and_exact_division`<br>`test_core.py::test_arr4_huge_values_do_not_break_rounding` |  |
| ARR-5 | `test_core.py::test_arr5_sort_by_exact_speed_then_ring` |  |
| ARR-6 | `test_core.py::test_arr6_order_and_exact_duplicates_do_not_matter` |  |
| ARR-7 | `test_core.py::test_arr7_fixture_matches_expected_and_oracle`<br>`test_core.py::test_arr7_fixture_count` |  |
| AUD-1 | `test_audit.py::test_aud1_segments_and_status`<br>`test_audit.py::test_aud1_inconsistent_and_implicit_reset` |  |
| AUD-2 | `test_audit.py::test_aud2_flags`<br>`test_audit.py::test_aud2_clean_timer_has_no_flags` |  |
| SIM-1 | `test_simulator.py::test_sim1_deterministic_for_a_seed` |  |
| SIM-2 | `test_simulator.py::test_sim2_injects_the_listed_faults` |  |
| SIM-3 | `test_simulator.py::test_sim3_truth_property_and_oracle_agreement` |  |
| SIM-4 | `test_simulator.py::test_sim4_live_races_are_deterministic_and_new`<br>`test_simulator.py::test_sim4_resumes_from_the_last_race_already_in_the_app` |  |
| SIM-5 | `test_simulator.py::test_sim5_simulator_data_never_changes_a_foreign_scenario`<br>`test_simulator.py::test_sim5_every_simulator_id_is_namespaced` |  |
| OPS-1 | `test_ops.py::test_ops1_three_services_with_health_gates` | scripts/check.sh (live) |
| OPS-2 | `test_ops.py::test_ops2_free_multiarch_base_images_pinned_by_tag` |  |
| OPS-3 | `test_ops.py::test_ops3_check_script_exists_and_uses_oracle` | scripts/check.sh (live) |
| OPS-4 | `test_ops.py::test_ops4_persistence_script_restarts_stack` | scripts/persistence.sh (live) |
| OPS-5 | `test_ops.py::test_ops5_start_files_for_every_desktop`<br>`test_ops.py::test_ops5_chosen_port_is_remembered` |  |
| OPS-6 | `test_ops.py::test_ops6_verify_is_isolated_and_complete` |  |

</details>
