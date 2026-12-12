#!/usr/bin/env bash
set -euo pipefail
script="$(cd "$(dirname "$0")/.." && pwd)/scripts/state-store.sh"
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
git init -q --bare "$root/remote"
git init -q -b main "$root/client"
cd "$root/client"
git config user.name Test
git config user.email test@example.invalid
git remote add origin "$root/remote"
echo '[]' > seen.json
git add seen.json
git commit -qm initial
git push -q origin main
base=$(git rev-parse HEAD)
bash "$script" load "$root/parent"
test -z "$(cat "$root/parent")"
echo '{"version":2}' > seen.json
bash "$script" save "$root/parent"
git fetch -q origin radar-state
test "$(git show FETCH_HEAD:seen.json)" = '{"version":2}'
first=$(git rev-parse FETCH_HEAD)
bash "$script" load "$root/parent"
test "$(cat "$root/parent")" = "$first"
bash "$script" save "$root/parent"
test "$(git ls-remote origin refs/heads/radar-state | cut -f1)" = "$first"
echo '{"version":2,"changed":true}' > seen.json
bash "$script" save "$root/parent"
# A stale parent must not overwrite newer state.
echo '{"version":2,"stale":true}' > seen.json
if bash "$script" save "$root/parent"; then exit 1; fi
test "$(git rev-parse HEAD)" = "$base"
test "$(git ls-remote origin refs/heads/main | cut -f1)" = "$base"
echo 'Testes de persistência Git: OK'
