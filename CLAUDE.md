# CLAUDE.md

Read and follow [AGENTS.md](AGENTS.md); it is the single set of agent instructions for this repo.

Claude-specific notes:
- Port 8000 may be taken on the dev machine: run the stack with `APP_PORT=8001 docker compose up -d --build`. The checks talk to the app inside the container, so they do not care about the host port.
- For broad, independent work (many opinions on an ambiguous rule, red-teaming a document) we used cheap swarm workers through `docs/arena/arena.py`. For code we did not use them: code is written here and checked against the spec, the oracle and the fixtures.
