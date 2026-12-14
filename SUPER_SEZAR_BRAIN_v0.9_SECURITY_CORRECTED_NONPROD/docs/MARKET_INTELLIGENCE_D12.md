# D12 — Market Intelligence

## Scope

D12 extends the independent Brain evidence intake with an additive `market_observation` kind and a deterministic Market Intelligence application service. Legacy `market` evidence, `market_trend`, and `compare` remain available and unchanged.

## Market observation contract

Required fields: `company`, `product`, `day`, `seller_type` (`COMPANY` or `COMPETITOR`), `seller`, `price`, `currency`, `region`, `channel`, `unit`, and `pack_size`. A company-price row uses `seller_type=COMPANY` and `seller` equal to the deployment company identifier. `observed_at` and `received_at` are optional UTC timestamps. Prices and pack sizes are exact decimal strings; the intake rejects non-positive values. Identity includes the seller and every comparison dimension plus observation day, so same-identity conflicting submissions are routed through existing evidence reconciliation rather than silently selected.

The generic evidence table and signed-export receipt path are reused. When `require_signed_evidence` is enabled, the existing authority gate remains mandatory; a registered signature authenticates the export and issuer, not the truth of the observation.

## Analysis operations

All analyses require explicit company, product, evidence identifiers, as-of or period dates, and exact comparison dimensions (currency, region, channel, unit, pack size). No implicit currency or unit conversion is performed.

- `market_position`: latest company observation and latest eligible observation per competitor; competitor low/high/median/arithmetic mean; absolute and percentage gap to median; ascending rank; exclusions and coverage sufficiency.
- `market_competitors`: chronological series, absolute/percentage movement, direction, last observation age, and changed sellers.
- `market_index`: equal-weighted arithmetic mean competitor-price index, base value 100, competitor coverage per period, and coverage change. It is not a market-share index.
- `market_signals`: deterministic threshold movement, broad same-direction movement, historical median/MAD outlier, low-coverage, and stale-evidence signals. Signal rules and evidence IDs are returned with every signal.
- `market_intelligence_read`: immutable snapshot retrieval with newly ingested and currently invalidated evidence indicators.

Each analysis is persisted through the existing immutable `intelligence_snapshots` store and fingerprint contract. Analysis requires a company-bound deployment. Market observations are retained for historical analysis for up to 3,650 days; the current-position freshness window is independently applied at analysis time. The result includes age in days, source authority status, and invalidation/change indicators on read. The snapshot records selected evidence IDs and parameters. No migration or parallel evidence store is introduced.

## Boundaries and limitations

The service produces descriptions and evidence signals only. It does not create a pricing recommendation, approve a decision, execute a commercial action, or claim causality. The mean and index use equal competitor weights because market-share or sales weights are not part of this evidence contract. There is no live market provider; observations must be supplied through the existing governed intake. Comparisons with legacy `market` records remain available only through their existing compatibility operations; legacy rows lack the dimensions and company-price identity required for D12 homogeneous positioning.

Historical market observations are retained for up to 3,650 days at intake so that period analysis is not truncated by the current-position freshness limit. Position freshness is evaluated separately when an as-of comparison is requested.
