#!/usr/bin/env bash
# Do several versions write the same rows for the registered model shadows? Before every deployment that changes
# code, libraries or stored data (docs/runbook.md, "the model shadows"). In Git Bash, in the project folder:
#
#   bash docs/research_journal/scripts/2026-12-24-shadow-comparison.sh [--last YYYY-MM-DD] VERSION VERSION...
#
# VERSION: a commit, the running one first; each is compared with the next. It can carry
#   ,image=NAME   another image, for changed libraries (default: walkforward:prod)
#   ,data=FOLDER  files that replace those of the same path below data/ (such as FOLDER/actions/actions.parquet)
# --last: the last of the five sessions; by default the last one that the evening job has written.
#
# About 2.5 minutes a version and 5 for the controls, up to 1 GB of memory. Throwaway containers without network
# or keys; data/ and the models are read-only, the manifest is a copy, the output goes to a temporary folder that
# is deleted (KEEP=1 keeps it; it names companies, so never publish it). Not while the evening jobs run.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
script="$here/2026-12-24-shadow-comparison.py"
native() { if command -v cygpath >/dev/null; then cygpath -m "$1"; else printf '%s\n' "$1"; fi; }

last=
if [ "${1:-}" = --last ]; then last=${2:?--last needs a date}; shift 2; fi
[ $# -ge 2 ] || { sed -n '2,15p' "${BASH_SOURCE[0]}"; exit 2; }
repo=$(dirname "$(git -C "$here" rev-parse --path-format=absolute --git-common-dir)") # also from a worktree
[ -f "$repo/data/manifest.sqlite" ] || { echo "no data folder in $repo"; exit 2; }
live="$repo/data/live/models"
if [ -z "$last" ]; then
  last=$(tail -qn 1 "$live"/*/predictions.log.jsonl | sed -E 's/.*"session": "([0-9-]+)".*/\1/' | sort | head -n 1)
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/shadow-comparison.XXXXXX")
cleanup() {
  if [ -n "${KEEP:-}" ]; then echo "kept: $(native "$work")"; return; fi
  case "$work" in */shadow-comparison.??????) rm -rf -- "$work" ;; esac
}
trap cleanup EXIT
w=$(native "$work") r=$(native "$repo") s=$(native "$script")
box=(env MSYS_NO_PATHCONV=1 docker run --rm --network none --memory 3g --cpus 2 --entrypoint python)

# what the comparison rests on, before and after
state() {
  sha256sum "$repo/data/manifest.sqlite" "$repo/data/actions/actions.parquet" "$repo/data/universe/universe.parquet" \
    "$live"/*/predictions.* | sha256sum
}

part() { # part VERSION KEY: the value behind ,KEY=
  local field
  while IFS= read -r field; do
    case "$field" in "$2="*) printf '%s\n' "${field#*=}" ;; esac
  done < <(tr ',' '\n' <<<"$1")
}

run() { # run NAME VERSION [option]: one version's rows into $work/out/NAME
  local name=$1 spec=$2 commit image data file mounts=()
  shift 2
  commit=${spec%%,*} image=$(part "$spec" image) data=$(part "$spec" data)
  mkdir -p "$work/code/$name" "$work/out/$name"
  git -C "$repo" archive "$commit" walkforward configs | tar -x -C "$work/code/$name"
  mkdir -p "$work/code/$name/data" "$work/code/$name/experiments/models"
  cp "$work/manifest.sqlite" "$work/out/$name/manifest.sqlite"
  if [ -n "$data" ]; then
    while IFS= read -r file; do
      [ -f "$repo/data/$file" ] || { echo "data/$file doesn't exist: only existing files can be replaced"; exit 2; }
      mounts+=(-v "$(native "$(cd "$data" && pwd)")/$file:/code/data/$file:ro")
    done < <(cd "$data" && find . -type f | sed 's|^\./||')
  fi
  "${box[@]}" -w /code -e PYTHONPATH=/code -v "$w/code/$name:/code:ro" -v "$r/data:/code/data:ro" \
    -v "$w/out/$name/manifest.sqlite:/code/data/manifest.sqlite" "${mounts[@]}" \
    -v "$r/experiments/models:/code/experiments/models:ro" -v "$s:/script.py:ro" -v "$w/out/$name:/out" \
    "${image:-walkforward:prod}" /script.py write /out --last "$last" "$@"
}

before=$(state)
"${box[@]}" -v "$r/data:/data:ro" -v "$w:/work" walkforward:prod -c "
from pathlib import Path
from walkforward.data.container import copy_manifest
copy_manifest(Path('/data/manifest.sqlite'), Path('/work/manifest.sqlite'))"
i=0
for spec in "$@"; do
  git -C "$repo" rev-parse --quiet --verify "${spec%%,*}^{commit}" >/dev/null || { echo "no commit ${spec%%,*}"; exit 2; }
  image=$(part "$spec" image)
  echo "${spec%%,*}: image $(docker image inspect "${image:-walkforward:prod}" --format '{{.Id}}')"
done
for spec in "$@"; do
  run "$i" "$spec"
  label=${spec%%,*}
  [ -z "$(part "$spec" image)" ] || label="$label in $(part "$spec" image)"
  [ -z "$(part "$spec" data)" ] || label="$label with data from $(basename "$(part "$spec" data)")"
  printf '%s\n' "$label" >>"$work/out/versions.txt"
  i=$((i + 1))
done
run again "$1"
run as-stored "$1" --own-start
if [ "$before" != "$(state)" ]; then
  echo "data/ changed during the run: repeat it when no job is running"
  exit 1
fi
echo "manifest, corporate actions, universe and stored rows unchanged during the run"
previous=${1%%,*}
for spec in "${@:2}"; do
  [ "$previous" != "${spec%%,*}" ] || continue
  echo "files in the code hash that differ, $previous to ${spec%%,*}:"
  git -C "$repo" diff --name-only "$previous" "${spec%%,*}" -- walkforward/features walkforward/labels \
    walkforward/models walkforward/research/walk_forward.py | sed 's/^/  /'
  previous=${spec%%,*}
done
"${box[@]}" -v "$s:/script.py:ro" -v "$w/out:/work:ro" -v "$(native "$live"):/live:ro" \
  walkforward:prod /script.py compare /work /live --last "$last"
