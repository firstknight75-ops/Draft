# Dependency and license verification

Prompt 01 engineering verification, 2026-12-13. Runtime declarations are in `requirements.lock.txt`; audit declarations in `verification/audit-test-requirements.lock.txt`. Initial host had rpds-py 2026.6.3 versus the audit pin 2026.9.1. All nine pinned Linux-compatible wheels were subsequently retrieved through the configured package index using `pip download --only-binary=:all:`. Their actual SHA-256 and license metadata are below. Wheel fingerprinting establishes received-byte identity; upstream artifact signature or independently published digest trust remains open.

| Exact wheel | SHA-256 of received bytes | Declared license metadata | Requires-Python | Wheel license entries |
|---|---|---|---|---|
| attrs-26.1.0-py3-none-any.whl | `c647aa4a12dfbad9333ca4e71fe62ddc36f4e63b2d260a37a8b83d2f043ac309` | MIT | >=3.9 | LICENSE |
| cffi-2.1.1-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl | `c1453022f490d2459a11819d83ad1d586e9ff65a12ac3e705ffebd46d3685dcf` | MIT-0 | >=3.10 | LICENSE |
| cryptography-50.0.0-cp311-abi3-manylinux_2_34_x86_64.whl | `82148ec5bddac30b51a5b3c1945075f896fa022cb93f8e4a01e9f6ee95292c5f` | Apache-2.0 OR BSD-3-Clause | >=3.9, !=3.9.0, !=3.9.1 | LICENSE, LICENSE.APACHE, LICENSE.BSD |
| jsonschema-4.26.0-py3-none-any.whl | `d489f15263b8d200f8387e64b4c3a75f06629559fb73deb8fdfb525f2dab50ce` | MIT | >=3.10 | COPYING |
| jsonschema_specifications-2025.9.1-py3-none-any.whl | `98802fee3a11ee76ecaca44429fda8a41bff98b00a0f2838151b113f210cc6fe` | MIT | >=3.9 | COPYING |
| pycparser-3.0-py3-none-any.whl | `b727414169a36b7d524c1c3e31839a521725078d7b2ff038656844266160a992` | BSD-3-Clause | >=3.10 | LICENSE |
| referencing-0.37.0-py3-none-any.whl | `381329a9f99628c9069361716891d34ad94af76e461dcb0335825aecc7692231` | MIT | >=3.10 | COPYING |
| rpds_py-2026.9.1-cp312-cp312-manylinux_2_17_x86_64.manylinux2014_x86_64.whl | `addeda51556dac7c1a2f14cda62db8b621cd12afba3091d03a96c72932387eab` | MIT | >=3.11 | LICENSE |
| typing_extensions-4.16.0-py3-none-any.whl | `481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8` | PSF-2.0 | >=3.9 | LICENSE |

CPython 3.12.16, Linux x86_64, SQLite 3.53.1 on the base host. Exact lock closure is platform-specific. Details of the offline hash-enforced installation and regression are in TEST_AND_REGRESSION_REPORT.md. Interpreter, SQLite and OpenSSL are native/runtime requirements; v0.9 entitlement expects `/usr/bin/openssl` when checking a configured entitlement. No requirements were added or changed. Runtime continues to operate without mandatory external network calls.

A-02 is PARTIAL overall: local Linux exact artifacts and test environment can be reproduced from the recorded wheel set, but external supplier checksum/provenance and Windows or native-package equivalence have not been independently verified. A-03 is PARTIAL: the wheel notice presence and metadata were examined, not redistribution clearance, transitively bundled native notice completeness, upstream maintenance, or advisory coverage. Do not infer supportability from license metadata alone. Keep the legacy overlay, alternative solver stack and all alternative candidate dependency sets outside the selected runtime until separately reconciled.
