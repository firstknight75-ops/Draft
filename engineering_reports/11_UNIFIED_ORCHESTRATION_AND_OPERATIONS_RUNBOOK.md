# 11 — Unified Brain Orchestration & Operations Runbook

## 1. End-to-End Intelligence Cycle (`rc3/orchestration/unified.py`)
`UnifiedBrainOrchestrator` executes the complete enterprise loop in two governed phases:
1. **`run_intelligence_cycle(...)`**:
   - Verifies license gate (when `license_required=True`) and `brain:execute` RBAC/MFA/tenant authorization.
   - Ingests & quality-scores operational dataset (`D01`), runs multidimensional slice-and-dice variance analytics (`D02`), optionally ingests licensed market intelligence (`D12`) & evaluates exogenous-adjusted management effectiveness (`D11`).
   - Generates probabilistic P10/P50/P90 forecasts & multi-shock scenarios (`D07`).
   - Evaluates multi-criteria decisions (`D05`) consuming rules (`D03`), pure skills (`D04`), evidence/confidence (`D08`), and adopted learning bindings (`D10`).
   - Produces an independent 13-part audit explanation (`D06`), optionally invokes external AI exclusively via `EnterpriseAITrustWorkspace` (`D14`) with automatic local continuation if blocked, and opens a prioritized operational follow-up case (`D09`).
2. **`complete_feedback_loop(...)`**:
   - Enforces independent four-eyes human approval (`D05`), records execution handoff, monitors forecast-vs-actual drift (`D07`), registers post-execution KPI evidence & rubric confidence (`D08`), records learning outcome (`D10`), and verifies/closes the operational case (`D09`).

## 2. Backup, Verification & Point-in-Time Recovery (`rc3/backup.py`, `rc3/cli.py`)
```bash
# Create hot consistent online SQLite backup + SHA-256 manifest
python -m rc3.cli backup create --db /path/to/brain.db --dir /path/to/backup_dir --label pre-upgrade

# Cryptographically verify backup manifest, SQLite PRAGMA integrity_check, and audit chains
python -m rc3.cli backup verify --dir /path/to/backup_dir

# Restore verified backup atomically to target path
python -m rc3.cli backup restore --dir /path/to/backup_dir --db /path/to/restored_brain.db
```
