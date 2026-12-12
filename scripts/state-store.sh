#!/usr/bin/env bash
# Keep mutable state out of the application branch. A normal push rejects races.
set -euo pipefail
[[ $# == 2 ]] || { echo 'Uso: state-store.sh load|save ARQUIVO_PARENT' >&2; exit 2; }
branch=refs/heads/radar-state
parent_file=$2
case "$1" in
  load)
    rm -f "$parent_file"
    if git ls-remote --exit-code origin "$branch" >/dev/null; then
      git fetch --no-tags origin "$branch"
      parent=$(git rev-parse FETCH_HEAD)
      git show "$parent:seen.json" > seen.json.tmp
      mv seen.json.tmp seen.json
      printf '%s\n' "$parent" > "$parent_file"
    else
      result=$?
      [[ $result == 2 ]] || exit "$result"
      # Existing main seen.json is the migration seed.
      printf '\n' > "$parent_file"
    fi
    ;;
  save)
    [[ -f "$parent_file" ]] || { echo 'Estado não carregado; publicação abortada.' >&2; exit 1; }
    parent=$(cat "$parent_file")
    blob=$(git hash-object -w seen.json)
    tree=$(printf '100644 blob %s\tseen.json\n' "$blob" | git mktree)
    if [[ -n "$parent" && "$tree" == "$(git rev-parse "$parent^{tree}")" ]]; then
      exit 0
    fi
    args=()
    if [[ -n "$parent" ]]; then args=(-p "$parent"); fi
    commit=$(git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
      commit-tree "$tree" "${args[@]}" -m 'Atualiza estado do Radar')
    git push origin "$commit:$branch"
    ;;
  *) exit 2 ;;
esac
