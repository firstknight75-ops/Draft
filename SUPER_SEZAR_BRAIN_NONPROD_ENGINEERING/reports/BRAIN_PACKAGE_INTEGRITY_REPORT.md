# BRAIN_PACKAGE_INTEGRITY_REPORT

## What was done

1. Baseline captured before any edit: `evidence/baseline_v1/tree_sha256.txt` (40 files).
2. The v1 artifact's own manifest was verified first: **59/59 OK**.
3. After the completion work, `SHA256SUMS` was regenerated for this tree and verified.
4. Two files were checked specifically for byte-identity against their shipped hashes:

| File | Shipped hash | Current | Result |
|---|---|---|---|
| `runtime/rc3/independent/schema.sql` | `7411eeadce14bf4e60980a6ae2148ed98325b310ac5cf928a8e0d272e845d9c6` | same | **byte-identical** |
| `runtime/tests/test_phase1_independent_brain.py` | `b75fc66ab6e98e9cd9535b8ddee4a70a215fe8cf873001f87026489cd3560403` | same | **byte-identical** |

The v1 baseline schema remains the authoritative v1 definition; every v2 object lives in
`schema_v2.sql` and is applied only through `migrate.py`. The original test suite was not
touched: the 10 shipped tests run unchanged and pass.

## `LOCALIZATION_COVERAGE.md` reconciliation — unchanged position

The v1 discrepancy (packaged CRLF `b069913f…` vs frozen `72567cf6…`, identical after LF
normalisation) concerns the **legacy RC3 tree**, which is not present in this repository. No
action could be taken and none was faked. The decision recorded in v1 is carried forward:
retain both references, keep the freeze gate OPEN, and request AUTH-BASE for canonical-LF
packaging. **The file was not overwritten to make a gate pass.**

## Signing

`SHA256SUMS` is an integrity manifest, **not a signature**. It proves the files match this
record; it does not prove who produced them. Asymmetric release signing remains AUTH-C01.

## Verified commands

```bash
cd SUPER_SEZAR_BRAIN_NONPROD_ENGINEERING
sha256sum -c SHA256SUMS     # all OK
```
