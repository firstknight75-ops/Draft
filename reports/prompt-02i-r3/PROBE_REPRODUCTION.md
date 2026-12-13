# Reproduce original and supplemental probes

Extract the authentic review ZIP into a scratch folder. Set RUNTIME to the absolute package runtime path and PYTHONPATH to the extracted harness directory. Run the original review_harness.py and extra_probes.py with Python 3.12. To retry the original multiprocess run, pass --concurrency to review_harness.py. The local failure output is preserved in logs/original-concurrency.stderr.

With the same environment variables, run `python -B reports/prompt-02i-r3/probe_receipt_processes.py` from repository root. To reproduce the original mutation reconciliation, run `python -B reports/prompt-02i-r3/run_original_selectors.py /path/to/original/mutation_check.py "$PWD"` from repository root. The runner applies the original literal definitions exclusively to disposable runtime copies. A selector that fails to match exactly once is marked NOT EXECUTED. The unmodified test modules run against the target between probes.
