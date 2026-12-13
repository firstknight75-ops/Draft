# Application and Brain ownership matrix

This matrix records the product boundary established by Model A. Customer ownership or control is subject to the applicable agreement. Technical hosting, backup custody and ownership are distinct. This explanatory document is neither a legally executed IP ownership agreement nor a substitute for contractual terms. The developer retains the original Brain IP. Subject to contract, the client controls its application-specific data, outputs and configuration. Common development source authorizes no shared runtime, customer data, learning or operational state.

| Asset or responsibility | IP owner | Customer or external application | Repository evidence and boundary |
|---|---|---|---|
| Source, architecture, algorithms | Retains ownership and release decisions | Operates provisioned artifact under agreement | `runtime/rc3/independent/engine.py`, `forecast.py`, `scheduling.py`, UIA v1.0 §1 and §3.1 |
| Reusable knowledge and skill framework | Owns framework and proprietary release assets | Controls authorized local knowledge, inputs and deployment-specific activation | `catalog.py:50–72,137–159`, `schema_v4.sql` |
| Signing and licensing mechanism | Controls publisher signing and licensing authority and protects private keys | Verifies releases and operates dedicated grants and pins locally | `entitlement.py:18–65`, `deployment.py:91–119`, `README.md:86–88` |
| External application and interface | Publishes Brain contracts | Owns or controls app, users' workflows and UI | `contracts/brain.cli.v1.schema.json`, `__main__.py:144–186`, UIA §3.1 |
| Company config and business data | Uses only within agreed operational scope | Owns or controls data, config, retention, backup and access | `config/deployment.example.json`, `store.py:123–174,440–456` |
| Decisions and outcomes | Provides governed analysis, evidence and recommendation mechanisms | Holds business approval authority, acts through its workflow/ERP and owns or controls resulting records | `management.py:201–263,292–398`, UIA §4 and §6 |
| Local learning and model state | Owns reusable learning and forecasting framework | Controls customer-derived state and activation in its instance | `management.py:408–443`, `model_governance.py:32–115`, `schema_v7.sql` |
| Deployment identity, protected configuration, audit records | Defines authorized provisioning and trust roots | Operates local credentials, logs, grants and recovery | `deployment.py:13–56`, `entitlement.py:24–39`, `audit_integrity.py:18–58,69–101` |
| Updates, support, recovery | Produces signed updates through a controlled release channel | Approves installation and controls data/backups and access in customer environment | `README.md:49–51,86–92`, UIA §7 Gate G. Complete update workflow remains a gap. |

Source references to Python modules in this matrix are under `runtime/rc3/independent/` unless a longer path is given. A shared read-only vendor public key or baseline policy artifact conveys no access to local customer records or to another Brain's state.
