#!/usr/bin/env bash
# Run only from the root of a fresh CI Bench. Do not reuse a developer site.
set -euo pipefail
umask 077
readonly helper=apps/erpnext/.github/helper/jimi
readonly site=test_jimi.localhost
[[ ${JIMI_TEST_SITE:?Missing disposable site} == "$site" && $CI == true ]]
[[ ! -e sites && ! -e evidence && ! -e ci-data ]]
export PATH="$PWD/env/bin:$PATH"
python3 "$helper/release_lock.py" sources
mkdir sites config logs evidence ci-data
printf 'frappe\nerpnext\n' > sites/apps.txt
readonly data="$PWD/ci-data"
readonly socket="$data/db.sock"
basedir=$(dirname "$(dirname "$(command -v mariadbd)")")
cat > sites/common_site_config.json <<EOF
{
  "db_type": "mariadb", "db_socket": "$socket",
  "redis_cache": "redis://127.0.0.1:19301",
  "redis_queue": "redis://127.0.0.1:19302",
  "redis_socketio": "redis://127.0.0.1:19302",
  "webserver_port": 19303, "socketio_port": 19304, "pause_scheduler": 1, "mute_emails": 1,
  "disable_telemetry": 1, "allow_tests": true
}
EOF

mariadb-install-db --no-defaults --basedir="$basedir" --datadir="$data/mysql" \
  --auth-root-authentication-method=socket --skip-test-db
mariadbd --no-defaults --basedir="$basedir" --datadir="$data/mysql" --socket="$socket" \
  --skip-networking --pid-file="$data/mysql.pid" --character-set-server=utf8mb4 \
  --collation-server=utf8mb4_unicode_ci --innodb-flush-log-at-trx-commit=2 > logs/mariadb.log 2>&1 &
pids=("$!")
trap 'kill "${pids[@]}" 2>/dev/null || true; wait || true' EXIT
mariadb-admin --no-defaults --socket="$socket" --protocol=socket --wait=15 ping
for port in 19301 19302; do
  redis-server --bind 127.0.0.1 --port "$port" --save '' --dir "$data" > "logs/redis-$port.log" 2>&1 &
  pid=$!
  pids+=("$pid")
  for _ in {1..50}; do
    kill -0 "$pid"
    if [[ $(redis-cli -p "$port" ping 2>/dev/null) == PONG ]]; then break; fi
    sleep 0.1
  done
  server=$(redis-cli -p "$port" info server | tr -d '\r')
  grep -qx "process_id:$pid" <<< "$server"
done

frappe() (
  cd sites
  ../env/bin/python -m frappe.utils.bench_helper frappe --site "$site" "$@"
)

frappe build --force --apps frappe,erpnext
env/bin/python "$helper/release_lock.py" record
printf '\n' | frappe new-site "$site" --db-type mariadb --db-socket "$socket" \
  --db-root-username "$(id -un)" --mariadb-user-host-login-scope localhost \
  --admin-password "$(openssl rand -hex 32)" --install-app erpnext
frappe list-apps --format json | env/bin/python "$helper/release_lock.py" installed
env/bin/python "$helper/release_lock.py" verify
frappe migrate
env/bin/python "$helper/release_lock.py" verify
status=0
env/bin/python "$helper/block1.py" || status=$?
env/bin/python "$helper/release_lock.py" verify
exit "$status"
