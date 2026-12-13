#!/bin/sh
# Run the historical regression against a fresh extraction plus the additive files.
set -eu
if [ "$#" -ne 1 ]; then
  printf 'Usage: %s /absolute/path/to/SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3.zip\n' "$0" >&2
  exit 2
fi
bundle=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
archive=$(realpath -- "$1")
expected=2ff5c711c986af010e79de51d63ac707f5150301deba39ba957d51f9cb20bdf9
actual=$(sha256sum -- "$archive")
actual=${actual%% *}
if [ "$actual" != "$expected" ]; then
  printf 'The RC3 v3 SHA-256 does not match.\n' >&2
  exit 2
fi
workspace=$(mktemp -d)
unzip -q "$archive" -d "$workspace"
repo="$workspace/SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3/SUPER_SEZAR_RC3_PHASE1"
cp -R "$bundle/runtime/rc3/independent" "$repo/rc3/"
cp "$bundle/runtime/tests/test_phase1_independent_brain"*.py "$repo/tests/"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
cd "$repo"
baseline=0
python3 -m unittest tests.test_phase1_no_change -v > "$workspace/pristine_baseline.log" 2>&1 || baseline=$?
regression=0
python3 -m unittest discover -s tests -t . -v > "$workspace/regression.log" 2>&1 || regression=$?
printf 'Logs: %s\nBaseline exit: %s\nRegression exit: %s\n' "$workspace" "$baseline" "$regression"
[ "$baseline" -eq 0 ] && [ "$regression" -eq 0 ]
