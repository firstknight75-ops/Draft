# 05 — Standalone Brain Architecture & Coexistence Boundary

## 1. Architectural Principle: Brain as a Standalone Product
SUPER SEZAR BRAIN (`rc3/`) operates as a **complete, self-contained enterprise intelligence, decision, governance, and trust platform** requiring only Python 3.11+, SQLite 3 (WAL mode), and `cryptography`:
- **Zero Reliance on Legacy RC2 Gateway (`:8787`)**: `HybridIdentityResolver` (`rc3/security/auth.py`) authenticates standalone `rc3s_...` sessions locally via `StandaloneIdentityStore` while preserving optional backward-compatible delegation to `GatewayIdentity` for non-`rc3s_` bearer tokens when co-deployed with RC2.
- **Centralized Persistence Boundary**: All SQLite connections flow exclusively through `rc3/db.py` (`Rc3Database`, `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`), verified by `security_scan.py::database_access_is_centralised`.
- **Mathematical Kernel Reuse Without Coupling**: `rc3/analytics/engine.py` invokes pure deterministic statistical functions from `brain/python/decision_worker.py` in-process without requiring any Node/gateway daemon.
- **Mandatory External AI Choke-Point**: Every external AI payload must pass through `EnterpriseAITrustWorkspace` (`rc3/trust/workspace.py`). `verify_no_external_ai_bypass()` statically scans all `129` Python files in `rc3/` and `brain/` to guarantee zero direct outbound LLM SDK/HTTP calls exist anywhere outside the Trust Workspace.

## 2. Layered Module Topology
1. **Persistence & Operations Layer**: `rc3/db.py`, `rc3/migrations/` (`0001`–`0009`), `rc3/backup.py`.
2. **Security, Identity, Licensing & Trust Layer (`D14`)**: `rc3/security/{vault,auth,licensing}.py`, `rc3/trust/workspace.py`.
3. **Governance & Audit Layer (`D13`)**: `rc3/governance/admin.py`.
4. **Foundational Intelligence Layer (`D01`–`D04`, `D08`, `D12`)**: `rc3/data/understanding.py`, `rc3/analytics/engine.py`, `rc3/knowledge/library.py`, `rc3/rules/{hierarchy,shadow}.py`, `rc3/edksl/{methods,signing,registry,execution}.py`, `rc3/evidence/engine.py`, `rc3/market/intelligence.py`.
5. **Decision, Forecast, Explanation & Execution Layer (`D05`–`D07`, `D09`, `D11`)**: `rc3/decision/{contracts,engine,explanation,intelligence}.py`, `rc3/forecast/{record,hierarchy,engine}.py`, `rc3/cases/manager.py`, `rc3/management/effectiveness.py`.
6. **Governed Operational Learning Layer (`D10`)**: `rc3/learning/{loop,operational}.py`.
7. **Unified Orchestration & Delivery Interfaces**: `rc3/orchestration/unified.py`, `rc3/service.py`, `rc3/cli.py`.
