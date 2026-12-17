# Strategic alignment v1 — multiple planning horizons

The authenticated public entry point remains `brain.cli/v1` with operation
`strategic_evaluate`; the immutable result is read through
`strategic_explain`. The dedicated JSON Schema is
`contracts/brain.strategic-alignment.v1.schema.json`.

## Calculation contract

Each objective declares its metric unit, planning horizon, direction,
reference value, positive normalization scale, non-negative weight, priority,
and optional hard minimum/maximum. The normalized impact is:

`(alternative_value - reference) × direction / scale`

where direction is +1 for maximize and −1 for minimize. Hard bounds are checked
against the original value before ranking. Missing values remain explicitly
missing; they are never imputed.

Weights must sum to exactly one independently for every
`(horizon, priority)` group. Decimal arithmetic is used throughout.

## Multiple horizons

Each horizon is scored and ranked independently. The engine does not add
annual, medium-term, and long-term scores together and does not invent a
cross-horizon precedence rule. The response therefore contains
`ranking_by_horizon` and `recommendations_by_horizon`. For a single-horizon
request, the legacy `ranking` and `recommendation` fields retain their
existing behavior. For a multi-horizon request, `ranking` and the singular
`recommendation` are empty/null until an explicitly approved cross-horizon
policy exists.

A horizon may still rank alternatives when another horizon has missing data.
The alternative's horizon-specific status identifies that limitation. A
mandatory-bound violation excludes that alternative from ranking in the
affected horizon. The full trace preserves raw values, raw impacts, normalized
impacts, weighted contributions, units, objective horizons, priorities,
evidence IDs, assumptions, and the strategy fingerprint.

## Request example

```json
{
  "contract": "brain.cli/v1",
  "operation": "strategic_evaluate",
  "input": {
    "company": "COMPANY-A",
    "strategy": {
      "annual_margin": {
        "unit": "percentage_points",
        "horizon": "2027",
        "direction": "maximize",
        "reference": "10",
        "scale": "2",
        "weight": "1",
        "priority": 0,
        "minimum": "10",
        "maximum": null
      },
      "long_term_cash": {
        "unit": "IQD",
        "horizon": "2029-2031",
        "direction": "maximize",
        "reference": "1000000",
        "scale": "500000",
        "weight": "1",
        "priority": 0,
        "minimum": null,
        "maximum": null
      }
    },
    "alternatives": {
      "A": {
        "effects": { "annual_margin": "12", "long_term_cash": "800000" },
        "evidence_ids": ["<evidence-id>"],
        "assumptions": ["Illustrative scenario only"]
      },
      "B": {
        "effects": { "annual_margin": "11", "long_term_cash": "1200000" },
        "evidence_ids": ["<evidence-id>"],
        "assumptions": ["Illustrative scenario only"]
      }
    }
  }
}
```

The example values are illustrative, not an approved company strategy. Every
result requires human review; a multi-horizon ranking is not a cross-horizon
approval recommendation.
