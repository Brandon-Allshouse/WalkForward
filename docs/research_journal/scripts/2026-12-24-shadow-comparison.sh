#!/usr/bin/env bash
# Do several versions write the same rows for the registered model shadows? Before every deployment that changes
# code, libraries or stored data (docs/runbook.md, "the model shadows"). In Git Bash, in the project folder:
#
#   bash docs/research_journal/scripts/2026-12-24-shadow-comparison.sh [--last YYYY-MM-DD] VERSION VERSION...
#
# VERSION: a commit, the running one first; each is compared with the next. It can carry
#   ,image=NAME   another image, for changed libraries (default: walkforward:prod)
#   ,data=FOLDER  files that replace those of the same path below data/ (such as FOLDER/actions/actions.parquet).
#                 Only files that data/ has: one that a step added is seen by both versions, so the comparison
#                 says nothing about it. Not the manifest either.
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
stop() { echo "error: $1" >&2; exit 2; }
[ $# -ge 2 ] || { sed -n '2,16p' "${BASH_SOURCE[0]}"; exit 2; }
repo=$(dirname "$(git -C "$here" rev-parse --path-format=absolute --git-common-dir)") # also from a worktree
[ -f "$repo/data/manifest.sqlite" ] || stop "no data folder in $repo"
live="$repo/data/live/models"
if [ -z "$last" ]; then
  ls "$live"/*/predictions.log.jsonl >/dev/null 2>&1 ||
    stop "no evening job has written rows: name the session with --last"
  last=$(tail -qn 1 "$live"/*/predictions.log.jsonl | sed -E 's/.*"session": "([0-9-]+)".*/\1/' | sort | head -n 1)
fi
[[ $last =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || stop "not a date: $last"

part() { # part VERSION KEY: the value behind ,KEY=
  local field
  while IFS= read -r field; do
    case "$field" in "$2="*) printf '%s\n' "${field#*=}" ;; esac
  done < <(tr ',' '\n' <<<"$1")
}

replaced() { (cd "$1" && find . -type f | sed 's|^\./||' | sort); } # replaced FOLDER: the files in it

check() { # check VERSION: everything that can be wrong with it, before anything runs
  local spec=$1 commit image id data file files field fields
  IFS=, read -ra fields <<<"$spec"
  commit=${fields[0]:-}
  git -C "$repo" rev-parse --quiet --verify "$commit^{commit}" >/dev/null || stop "no commit '$commit'"
  for field in "${fields[@]:1}"; do
    case "$field" in image=?* | data=?*) ;; *) stop "unknown or empty option '$field' (image=NAME, data=FOLDER)" ;; esac
  done
  image=$(part "$spec" image) data=$(part "$spec" data)
  id=$(docker image inspect "${image:-walkforward:prod}" --format '{{.Id}}' 2>/dev/null) ||
    stop "no image '${image:-walkforward:prod}', or Docker isn't running"
  echo "$commit: image $id"
  [[ $spec == *,data=* ]] || return 0
  [ -d "$data" ] || stop "no folder '$data'"
  files=$(replaced "$data")
  [ -n "$files" ] || stop "'$data' holds no file, so it would replace nothing"
  while IFS= read -r file; do
    case "$file" in manifest.sqlite*) stop "'$data' holds a manifest: every version gets a copy of today's" ;; esac
    [ -f "$repo/data/$file" ] || stop "data/$file doesn't exist: only files that data/ has can be replaced"
  done <<<"$files"
}
for spec in "$@"; do check "$spec"; done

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
      mounts+=(-v "$(native "$(cd "$data" && pwd)")/$file:/code/data/$file:ro")
    done < <(replaced "$data")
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
