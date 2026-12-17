#!/usr/bin/env bash
# Run from repository root with the isolated interpreter and SQLite library on PATH/LD_LIBRARY_PATH.
set -eu
logs=$(mktemp -d)
echo "Results: $logs"
cd SUPER_SEZAR_BRAIN_v0.9_SECURITY_CORRECTED_NONPROD/runtime
export PYTHONPATH="$PWD/..:$PWD:$PWD/tests"
export PYTHONPYCACHEPREFIX="$logs/pycache"
python - "$logs" <<'PY'
from pathlib import Path
import unittest,sys

def names(suite):
    for case in suite:
        if isinstance(case, unittest.TestSuite):
            yield from names(case)
        else:
            yield case.id()

loader=unittest.defaultTestLoader
all_tests=list(names(loader.discover('tests')))
if loader.errors or len(set(all_tests)) != len(all_tests):
    raise RuntimeError(loader.errors or 'duplicate IDs')
print('Discovered',len(all_tests),flush=True)
# Partition the slow class separately, distributing slower end-to-end tests.
slow=[t for t in all_tests if t.startswith('test_general_management_lifecycle.')]
rest=[t for t in all_tests if t not in slow]
for i in range(2):
    group = slow[i::2] + rest[i::2]
    Path(sys.argv[1],str(i)+'.ids').write_text(''.join(t+'\n' for t in group))
PY
pids=()
for i in 0 1; do
    mapfile -t ids < "$logs/$i.ids"
    python -m unittest -v "${ids[@]}" >"$logs/$i.txt" 2>&1 &
    pids+=("$!")
done
rc=0
for i in 0 1; do
    if wait "${pids[$i]}"; then echo "Shard $i exit 0"; else echo "Shard $i exit $?"; rc=1; fi
    tail -5 "$logs/$i.txt"
done
exit "$rc"
