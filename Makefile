PY ?= python3
MONTH_DB = data/month/aviation_2015-01.db
.PHONY: help demo load test serve clean month eval

help:
	@echo "make demo    build the database from the bundled sample (10 fake flights, a few seconds)"
	@echo "make load    build it from the real Kaggle data in data/raw/ (first week of January 2015 by default)"
	@echo "             other dates: make load START=2015-03-01 END=2015-03-31"
	@echo "make test    run the tests (no network, no API key)"
	@echo "make serve   start the UI at http://127.0.0.1:8920"
	@echo "make month   build $(MONTH_DB), all of January 2015, for the agent evaluation"
	@echo "make eval    run the agent evaluation (needs pip install anthropic and ANTHROPIC_API_KEY)"

START ?= 2015-01-01
END ?= 2015-01-07

demo:
	$(PY) load.py --raw data/fixture

load:
	$(PY) load.py --start $(START) --end $(END)

test:
	$(PY) test_ontology.py
	$(PY) test_agent.py

serve:
	$(PY) app.py

month:
	mkdir -p data/month
	$(PY) load.py --start 2015-01-01 --end 2015-01-31 --db $(MONTH_DB)

eval:
	$(PY) -m agent.eval run --db $(MONTH_DB)

clean:
	rm -f aviation.db
	rm -rf __pycache__
