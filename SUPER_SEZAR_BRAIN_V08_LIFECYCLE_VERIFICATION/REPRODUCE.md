# Reproduce v0.8 verification

All runtime test actions occurred in disposable directories. The two local
execution fixture authorities use newly generated ephemeral Ed25519 keys
and no production credentials. Use CPython 3.12 on POSIX.

1. Confirm the v0.7 archive SHA-256 in `logs/00-v07-archive-sha256.log`. Extract
   v0.7 as a separate control and verify `SHA256SUMS` there.
2. Use a fresh extraction of the named v0.8 source archive and verify its
   `SHA256SUMS`. From the v0.8 source root:

```sh
python -m venv /tmp/sezar-v08-check
/tmp/sezar-v08-check/bin/python -m pip --disable-pip-version-check install \
  -r verification/audit-test-requirements.lock.txt
/tmp/sezar-v08-check/bin/python -m pip check
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runtime /tmp/sezar-v08-check/bin/python \
  -m unittest discover -s runtime/tests -v
sha256sum -c SHA256SUMS
```

3. Run all applicable inherited verification scripts from an independent
   directory that contains this evidence bundle. With absolute archive and source
   paths, use:

```sh
python run_checks.py /path/to/evidence /path/to/v08-root /path/to/v07-root \
  /tmp/sezar-v08-check/bin/python /path/to/v4.zip /path/to/v6.zip /path/to/v07.zip
```

The migration verifier accepts only pinned archive hashes. A prior backup is
restored and checked using its original software. Two lifecycle tests exercise
real CLI subprocesses and the filesystem outbox. The external executors and
observers in those runs process fixtures. There are no external accounts or
real payment, dispatch, inventory or production changes.

`commands.json` contains exact per-run command lines and exit codes. The
clean-install command used the full test dependency lock. The independent clean
extraction came after packaging, and both its pre- and post-test manifests are
included. Logs bundled inside the source archive are inherited v0.7 records;
the current v0.8 logs are this companion bundle.
