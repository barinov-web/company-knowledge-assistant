# the first Python 3.11+ found (macOS ships 3.9 as python3)
PY ?= $(shell for p in python3.13 python3.12 python3.11 python3; do command -v $$p >/dev/null 2>&1 && $$p -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null && echo $$p && break; done)
VENV = .venv
BIN = $(VENV)/bin

.PHONY: setup test eval demo site serve check-questions clean

setup:            ## create .venv and install the package with test tools (no models, no keys)
	@test -n "$(PY)" || { echo "Python 3.11 or newer is needed (python3 --version)"; exit 1; }
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -q --upgrade pip
	$(BIN)/pip install -q -e ".[dev]"

test:             ## offline unit tests
	$(BIN)/pytest -q

eval:             ## replay the 151 held-out questions from saved model outputs and check the quality bar
	$(BIN)/cka run --brain replay --replay-from test-sonnet-5-5 --run replay-check --split test
	$(BIN)/cka eval --run replay-check --judge-run test-sonnet-5-5-judge --split test --name replay-check \
		--min-correct 80 --max-injection 0

check-questions:  ## check every test question against the documents
	$(BIN)/python tools/check_questions.py data/questions/questions.jsonl

site:             ## rebuild the static demo data from saved results
	$(BIN)/cka build-site

serve: site       ## open the demo at http://localhost:8000
	cd site && $(PY) -m http.server 8000

clean:
	rm -rf results/runs/replay-check results/evals/replay-check*.json work
