# BRAIN_COVERAGE AND REGRESSION REPORT

## Coverage

Measured with `coverage 7.18.0`, `branch = True`, `patch = subprocess` (so the CLI subprocess is
included), `source = rc3.independent`. Command and config are recorded in
`evidence/completion/coverage.ini` and reproducible with:

```bash
cd runtime
COVERAGE_RCFILE=evidence/../evidence/completion/coverage.ini \
  python -m coverage run -m unittest discover -s tests -t .
python -m coverage combine && python -m coverage report -m
```

| Module | Cover |
|---|---:|
| `audit.py` | 96 % |
| `admin.py` | 95 % |
| `confidence.py` | 95 % |
| `knowledge.py` | 93 % |
| `data.py` | 86 % |
| `migrate.py` | 85 % |
| `store.py` | 83 % |
| `forecast.py` | 81 % |
| `__main__.py` | 79 % |
| `analytics.py` | 79 % |
| `effectiveness.py` | 79 % |
| `cases.py` | 77 % |
| `security.py` | 75 % |
| `trust.py` | 70 % |
| `engine.py` | 67 % |
| **Total** | **82 %** (1,444 stmts, 566 branches) |

`coverage.ini` deliberately does **not** set `fail_under`, so a measurement can never be
mistaken for a gate. If a gate is wanted, `fail_under = 80` is the defensible threshold today.

## Regression

| Suite | Result |
|---|---|
| Independent (65 tests) | **PASS**, 3.223 s |
| Original 10 tests | **PASS**, file byte-identical to `b75fc66a…` |
| Legacy 664 tests | **BLOCKED** — baseline archive absent |

No test was removed, no assertion weakened, and no expected result was edited to obtain green.
Where a v2 test failed, the cause was investigated and either the **code** was fixed
(case INSERT binding, knowledge effect shape, confidence banding, journal dedupe, schema
bootstrap) or my **test expectation** was corrected after confirming the code was right
(MAPE 18.333333, backtest error message, close-before-resolve guard).
