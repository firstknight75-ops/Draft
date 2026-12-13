# Reproduce this audit

Run on Linux with CPython 3.12, Node and OpenSSL available. The audit used a
private virtual environment and ephemeral runtime directories. Supply the
archived inputs with hashes listed in V07_VERSION_COMPARISON.json. Preserve the
ZIPs and extract only into temporary directories after verifying their hashes
and checking ZIP paths. Each v0.7 extraction should contain its named top-level
folder. Place the contents below the top root(s) of v5, RC4, and Final Blocker
under work/brain-v5, work/rc4, and work/final-blocker respectively.

From the audit root (the folder that contains the logs and tools), create the
following data locations:

- work/first/SUPER_SEZAR_BRAIN_UNIFIED_NONPROD_v0.7
- work/repeat/SUPER_SEZAR_BRAIN_UNIFIED_NONPROD_v0.7
- work/brain-v5, work/rc4, work/final-blocker

```sh
python -m venv work/venv
work/venv/bin/python -m pip --disable-pip-version-check --retries 0 --timeout 8 install \
  -r work/first/SUPER_SEZAR_BRAIN_UNIFIED_NONPROD_v0.7/requirements.lock.txt
work/venv/bin/python -m pip check
work/venv/bin/python -m pip --disable-pip-version-check --retries 0 --timeout 8 install coverage==7.14.1
python tools/run_suites.py work logs /absolute/path/to/v4.zip /absolute/path/to/v6.zip
```

The same runner emits separately recorded commands, times and exit codes.
`audit_cli.py` writes only fixture data in a private temporary directory and
starts the true packaged CLI for each request. Its fixtures sign locally and
use no live provider keys. Run manifest verification in each package root
with `sha256sum -c SHA256SUMS`. The first Final Blocker targeted run lacked
NumPy. The rerun added `numpy==2.3.5 scipy==1.17.0` after all v0.7 verification.
The comparator Phase 1 discovery command, from each comparator root, was
`timeout 50s env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" /absolute/path/to/work/venv/bin/python -m unittest discover -s tests -t . -p 'test_phase1_*.py' -v`.
The package contains the complete outputs of those commands. The audit
assembly script reads the original ZIPs and the recovered logs.

The `SHA256SUMS` in this evidence package covers audit outputs and tools.
It is distinct from both the audited archive's external digest and the audited
archive's embedded manifest.
