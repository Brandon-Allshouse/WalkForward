#!/usr/bin/env bash
# The one reading of the two frozen models on 2028-01-10 (docs/research_journal/2026-12-25-model-shadows-second-
# reading.md), and its test. In Git Bash, in the project folder:
#
#   bash docs/research_journal/scripts/2026-12-25-shadow-reading.sh test KEPT
#   bash docs/research_journal/scripts/2026-12-25-shadow-reading.sh read OUT
#
# test: predictions and labels of 2026-12-18 to 2026-12-24 against the rows the evening job stored, on the
#       corporate actions of that day. KEPT holds both (live_models/, actions_before_repair.parquet). No ranking.
# read: not before 2028-01-10. Calculates the 252 sessions into OUT, a new folder outside the project, then prints
#       the figure. About 5 hours. After an interruption run it again: it goes on where it was, with the copies of
#       the manifest, the corporate actions and the stock lists that it made at the start.
#
# Fixed: the commit, the image, both model versions and this script; its checksums are in the entry. Throwaway
# containers without network or keys; data/ and the models are read-only, the manifest is a copy. Not while the
# evening jobs run.
set -euo pipefail

commit=c2de7bdaab50802cca60507e003c9bd15045d45e
image=sha256:f98d5e2032f6f411d0c0e29b0ffae5f4b46bf7c9ab635949f4b17d796dd3a32d
look=2028-01-10

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
script="$here/2026-12-25-shadow-reading.py"
entry="$here/../2026-12-25-model-shadows-second-reading.md"
native() { if command -v cygpath >/dev/null; then cygpath -m "$1"; else printf '%s\n' "$1"; fi; }
stop() { echo "error: $1" >&2; exit 2; }
checksum() { tr -d '\r' <"$1" | sha256sum | cut -d ' ' -f 1; }

[ $# -eq 2 ] || { sed -n '2,18p' "${BASH_SOURCE[0]}"; exit 2; }
what=$1 folder=$2
case "$what" in test | read) ;; *) stop "'$what' is neither test nor read" ;; esac
# New York's rule written out: Git Bash has no time zone data and would silently take "America/New_York" for GMT.
# The Python part checks the date again.
if [ "$what" = read ] && [[ $(TZ=EST5EDT,M3.2.0,M11.1.0 date +%F) < $look ]]; then
  stop "the reading is on $look, not before"
fi
for file in "${BASH_SOURCE[0]}" "$script"; do
  sum=$(checksum "$file")
  echo "$(basename "$file"): $sum"
  grep -q "$sum" "$entry" || stop "the entry names another checksum for $(basename "$file")"
done
repo=$(dirname "$(git -C "$here" rev-parse --path-format=absolute --git-common-dir)") # also from a worktree
[ -f "$repo/data/manifest.sqlite" ] || stop "no data folder in $repo"
git -C "$repo" rev-parse --quiet --verify "$commit^{commit}" >/dev/null || stop "no commit $commit"
docker image inspect "$image" >/dev/null 2>&1 || stop "no image $image (docker load it from its copy), or no Docker"

if [ "$what" = read ]; then
  lower() { native "$(realpath -m "$1")" | tr '[:upper:]' '[:lower:]'; }
  for project in "$repo" "$(git -C "$here" rev-parse --show-toplevel)"; do
    [[ "$(lower "$folder")/" != "$(lower "$project")/"* ]] || stop "OUT must lie outside the project"
  done
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/shadow-reading.XXXXXX")
trap 'case "$work" in */shadow-reading.??????) rm -rf -- "$work" ;; esac' EXIT
mounts=()
if [ "$what" = test ]; then
  kept=$(cd "$folder" && pwd) || stop "no folder '$folder'"
  (cd "$kept" && sha256sum --quiet -c - <<'SUMS') || stop "'$folder' doesn't hold the rows and actions of 2026-12-24"
fa8ef23cbbb77510d253d90b524b006144286fe80f3d29aeab8debe6c0c900db  actions_before_repair.parquet
7681a260227433ebfa82a052b37ec47e0546d0722e97e2d3e858c5a607b5240e  live_models/ridge_15m_lean_shadow/predictions.parquet
d284e7a898a51749b9c7c67dd667144a33b7afbe4bec252f2a16515d416e5bdc  live_models/ridge_30m_lean_shadow/predictions.parquet
SUMS
  out="$work/out"
  actions="$kept/actions_before_repair.parquet"
  # only the predictions: the folder also holds figures
  for name in ridge_15m_lean_shadow ridge_30m_lean_shadow; do
    mounts+=(-v "$(native "$kept")/live_models/$name/predictions.parquet:/stored/$name/predictions.parquet:ro")
  done
else
  out=$folder
  actions="$repo/data/actions/actions.parquet"
fi
mkdir -p "$out/inputs"
free=$(df -Pk "$out" | awk 'NR == 2 { print int($4 / 1024 / 1024) }')
[ "$free" -ge 5 ] || stop "only $free GB free for the output, 5 are needed"
mkdir -p "$work/code/data" "$work/code/experiments/models"
out=$(cd "$out" && pwd)
git -C "$repo" archive "$commit" walkforward configs | tar -x -C "$work/code"
w=$(native "$work") r=$(native "$repo")
box=(env MSYS_NO_PATHCONV=1 docker run --rm --network none --memory 3g --cpus 2 --entrypoint python)
in="$out/inputs" i=$(native "$out/inputs")
if [ ! -f "$in/complete" ]; then
  "${box[@]}" -v "$r/data:/data:ro" -v "$i:/inputs" "$image" -c "
from pathlib import Path
from walkforward.data.container import copy_manifest
copy_manifest(Path('/data/manifest.sqlite'), Path('/inputs/manifest.sqlite'))"
  cp "$actions" "$in/actions.parquet"
  cp "$repo/data/universe/universe.parquet" "$in/universe.parquet"
  touch "$in/complete"
fi
(cd "$in" && sha256sum actions.parquet universe.parquet)
run() {
  "${box[@]}" -w /code -e PYTHONPATH=/code -v "$w/code:/code:ro" -v "$r/data:/code/data:ro" \
    -v "$i/manifest.sqlite:/code/data/manifest.sqlite" \
    -v "$i/actions.parquet:/code/data/actions/actions.parquet:ro" \
    -v "$i/universe.parquet:/code/data/universe/universe.parquet:ro" "${mounts[@]}" \
    -v "$r/experiments/models:/code/experiments/models:ro" -v "$(native "$script"):/script.py:ro" \
    -v "$(native "$out"):/out" "$image" /script.py "$@"
}
if [ "$what" = test ]; then
  run rows /out/rows --test
  run batch /out/batch
  run compare /out /stored
else
  more=3
  while [ $more -eq 3 ]; do
    more=0
    run rows /out/rows || more=$?
  done
  [ $more -eq 0 ] || stop "the rows weren't finished (code $more)"
  run read /out/rows
fi
