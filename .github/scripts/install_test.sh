#!/bin/bash
# Follows README.md and docs/ on a clean machine: demo, start, agent, backup, restore, password reset.
set -euo pipefail
B=http://localhost:8080
J=$(mktemp)
say() { printf '\n== %s\n' "$*"; }
api() { # METHOD PATH [JSON]
  local csrf; csrf=$(awk '$6 == "backroom_csrf" { print $7 }' "$J")
  curl -sS --fail-with-body -b "$J" -c "$J" -X "$1" "$B/api/v1$2" -H "x-csrf-token: $csrf" -H 'content-type: application/json' ${3:+-d "$3"}
}
login() { : > "$J"; api POST /auth/login "{\"email\":\"$1\",\"password\":\"$2\"}" > /dev/null; }
healthy() {
  for _ in $(seq 1 60); do
    if [ "$(docker inspect -f '{{.State.Health.Status}}' backroom-web-1 backroom-worker-1 2>/dev/null | sort -u)" = healthy ]; then return 0; fi
    sleep 2
  done
  docker compose ps; docker compose logs --tail 40; echo 'Not healthy'; exit 1
}

say 'Settings, with the kind of password the guide suggests'
cp .env.example .env
# A fixed tail makes sure every awkward base64 character is covered.
sed -i "s|^BACKROOM_DB_PASSWORD=.*|BACKROOM_DB_PASSWORD=$(openssl rand -hex 12)/a+b=|" .env

say 'Demo company, then start'
docker compose run --rm web demo --days 30
docker compose up -d --build
healthy
docker compose ps

say 'The web app and sign-in'
curl -fsS "$B/" | grep -qi '<title>'
login andrea@tycjdev.example Backroom-demo-1
before=$(api GET /agents/summary | jq .agents)

say 'The agent, installed with the published command'
token=$(api POST /agent-tokens '{"name":"install test"}' | jq -r .token)
curl -fsSL "$B/api/v1/agent/downloads/install-linux.sh" | sudo sh -s -- --server "$B" --token "$token"
sleep 3
systemctl is-active backroom-agent
[ "$(api GET /agents/summary | jq .agents)" = "$((before + 1))" ]
api GET "/agents?q=$(hostname)" | jq -e '.items | length == 1 and .[0].reports >= 1'

say 'Backup and restore'
./deploy/backup.sh
api POST /kb '{"title":"Written after the backup","body":"x","status":"published"}' > /dev/null
ASSUME_YES=yes ./deploy/restore.sh "$(ls backups/*.dump)"
healthy
login andrea@tycjdev.example Backroom-demo-1
[ "$(api GET '/kb?q=Written%20after%20the%20backup' | jq '.items | length')" = 0 ]

say 'Password reset from the server'
printf 'A-new-password-42\nA-new-password-42\n' | docker compose exec -T web python -m backroom.reset_password andrea@tycjdev.example
login andrea@tycjdev.example A-new-password-42

say 'Start again, empty, for real use'
docker compose down -v
docker compose up -d
healthy
curl -fsS "$B/health"
printf '\nInstall test passed.\n'
