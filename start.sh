#!/usr/bin/env sh
# Start everything and open the page. Needs only Docker. Usage: ./start.sh  (stop: docker compose down)
cd "$(dirname "$0")" || exit 1
fail() { echo; echo "$1"; exit 1; }
command -v docker >/dev/null 2>&1 || fail "Docker не знайдено. Встановіть Docker Desktop: https://www.docker.com/products/docker-desktop/"
docker info >/dev/null 2>&1 || fail "Docker встановлено, але він не запущений. Відкрийте Docker Desktop, дочекайтеся запуску і спробуйте ще раз."
saved=$(sed -n "s/^APP_PORT=//p" .env 2>/dev/null)   # the port that worked last time
ports=${APP_PORT:-"$saved 8000 8001 8002 8003 8010 18000"}
ok=""
for p in $ports; do
  echo "Запускаю на порту $p (перший раз це може тривати кілька хвилин)..."
  if out=$(APP_PORT=$p docker compose up -d --build 2>&1); then ok=$p; break; fi
  case "$out" in
    *"already allocated"*|*"already in use"*|*"not available"*) echo "Порт $p зайнятий іншою програмою, пробую наступний." ;;
    *) echo "$out"; fail "Не вдалося запустити. Текст помилки вище." ;;
  esac
done
[ -n "$ok" ] || fail "Усі порти зайняті. Вкажіть вільний: APP_PORT=9123 ./start.sh"
# Remember the port: a later plain "docker compose ..." must not go back to a busy one.
{ grep -v "^APP_PORT=" .env 2>/dev/null; echo "APP_PORT=$ok"; } > .env.new && mv .env.new .env
url="http://localhost:$ok"
echo
echo "Готово: $url"
echo "Зупинити (дані збережуться): docker compose down"
[ -n "$NO_BROWSER" ] || open "$url" 2>/dev/null || xdg-open "$url" >/dev/null 2>&1 || true
