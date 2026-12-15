PY ?= python3
.PHONY: help demo load test serve clean

help:
	@echo "make demo    build the database from the bundled sample (10 fake flights, a few seconds)"
	@echo "make load    build it from the real Kaggle data in data/raw/ (first week of January 2015 by default)"
	@echo "             other dates: make load START=2015-03-01 END=2015-03-31"
	@echo "make test    run the tests"
	@echo "make serve   start the UI at http://127.0.0.1:8920"

START ?= 2015-01-01
END ?= 2015-01-07

demo:
	$(PY) load.py --raw data/fixture

load:
	$(PY) load.py --start $(START) --end $(END)

test:
	$(PY) test_ontology.py

serve:
	$(PY) app.py

clean:
	rm -f aviation.db
	rm -rf __pycache__
