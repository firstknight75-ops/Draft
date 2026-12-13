# Data contracts and canonical model

`runtime/rc3/independent/data.py:TYPES` defines supported entry schemas. `entity_fields` is the single identity definition used at intake and stored matching; decimals are exact and normalized only for value equality. Identifiers are opaque and scoped by company and kind. Units/currency/grain and observation date enter identity where specified, so measures of different grain are not merged. Existing app-supplied product, customer, site and entity codes remain stable.

| Entity family | Current representation | Required extension |
|---|---|---|
| Company, SKU, customer | Company with product/customer identifier and kind-specific facts | Source-specific aliases, canonical IDs and governed changes without overwriting history |
| Supplier, branch, warehouse | Market competitor, performance site, typed entity observations; no authoritative supplier/branch/warehouse registry | Explicit entity types and temporal foreign keys; location hierarchy and source precedence |
| Transaction and execution | Dated performance and receipt references; no universal transaction entity | Stable source transaction identity and provenance, directional links to entities; maintain distinctions between external execution evidence and an approval |
| Observation | Date or observation timestamp, value, measure/unit, currency and kind | Effective time vs recorded time and correction/supersession policy with approval and impact |
| Issue and sufficiency | Field issues, duplicate/conflict reasons, evidence ID and versioned conflict snapshots | Auditable resolve/withdraw actions and reusable eligibility for every analytical consumer |

An incoming duplicate never replaces a stored body. When equivalent records share an authority receipt scope, intake returns the original admitted body and reports the new submission provenance separately; exact replay remains idempotent. Distinct signed receipts and manual versus signed observations remain separate until an explicit authority precedence contract exists. Existing selection-level grain checks govern this case. Historical stored duplicates are left untouched.
