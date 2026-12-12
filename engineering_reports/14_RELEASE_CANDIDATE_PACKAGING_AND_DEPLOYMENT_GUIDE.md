# 14 — Standalone Brain Release Candidate Packaging & Deployment Guide

## 1. Release Candidate Artifacts (`/home/user/Draft/release_candidate/`)
- **Archive**: `SUPER_SEZAR_BRAIN_RC4_STANDALONE_2026-12-12.zip`
- **Size**: `10,729,881` bytes
- **SHA-256**: `702f91872d58b070401eef911c821bc3672e37791bf44574a72eddc423772b18`
- **Companion Manifests**: `SHA256SUMS.txt`, `RELEASE_MANIFEST.json`, `PROVENANCE.json`, `BASELINE_VS_FINAL_DIFF.json`

## 2. Standalone Installation & Verification Procedure
```bash
# 1. Verify archive integrity
sha256sum -c SHA256SUMS.txt

# 2. Extract archive and create isolated Python 3.11+ virtual environment
unzip SUPER_SEZAR_BRAIN_RC4_STANDALONE_2026-12-12.zip -d /opt/sezar_brain
cd /opt/sezar_brain/SUPER_SEZAR_RC3_PHASE1_2026-12-12_NONPROD_v3/SUPER_SEZAR_RC3_PHASE1
python3 -m venv .venv
.venv/bin/pip install cryptography pytest pytest-cov

# 3. Provision 256-bit vault master key & service token
export RC3_VAULT_MASTER_HEX="$(openssl rand -hex 32)"
export RC3_SERVICE_TOKEN="$(openssl rand -hex 24)"

# 4. Apply migrations (0001..0009) & seed baseline registries
.venv/bin/python -m rc3.cli migrate --db /var/lib/sezar/brain.db
.venv/bin/python -m rc3.cli seed --db /var/lib/sezar/brain.db

# 5. Verify hash-chained audit ledgers & static Trust Workspace anti-bypass
.venv/bin/python -m rc3.cli audit-verify --db /var/lib/sezar/brain.db
.venv/bin/python -m rc3.cli trust-bypass-check

# 6. Start standalone Brain HTTP service (zero dependency on RC2 :8787)
.venv/bin/python -m rc3.cli serve --db /var/lib/sezar/brain.db --host 127.0.0.1 --port 8791
```
