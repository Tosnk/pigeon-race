# pigeon-race

Сезонний застосунок клубу поштових голубів. Він приймає події таймерів на `POST /events` і віддає результати перегонів на `GET /races/{race_id}/results`. Симулятор таймерів у `docker compose` надсилає сезон зі збоями.

## Запуск (потрібен лише Docker)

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

- Застосунок слухає на http://localhost:8000. Документація API: `/docs`. Якщо порт 8000 зайнятий, задайте `APP_PORT=8001`.
- `check.sh` порівнює працюючий застосунок з еталонним оракулом і з «істиною» симулятора.
- `persistence.sh` перевіряє, що дані переживають `down`/`up`.

## Що читати

1. [`REPORT.md`](REPORT.md): звіт для рецензента (що зроблено, як перевірено, чого бракує, час і витрати).
2. [`docs/spec.md`](docs/spec.md): вимоги з ID, контракт API, критерії приймання.
3. [`docs/architecture.md`](docs/architecture.md): рішення з обґрунтуванням (D1–D6) і припущення.
4. [`docs/arena/`](docs/arena/): як ми ухвалювали рішення з AI-агентами (сирі дані).
5. [`AGENTS.md`](AGENTS.md): інструкції для агентів, за якими писався код.
