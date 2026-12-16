PY ?= python3
.PHONY: help demo load test serve clean wiki wiki-eval

help:
	@echo "make demo      build the database from the bundled sample (10 fake flights, a few seconds)"
	@echo "make load      build it from the real Kaggle data in data/raw/ (first week of January 2015 by default)"
	@echo "               other dates: make load START=2015-03-01 END=2015-03-31"
	@echo "make test      run the tests"
	@echo "make serve     start the UI at http://127.0.0.1:8920"
	@echo "make wiki      regenerate the wiki's per-object-type pages from ontology.py"
	@echo "make wiki-eval run the wiki's retrieval/citation evaluation"

START ?= 2015-01-01
END ?= 2015-01-07

demo:
	$(PY) load.py --raw data/fixture

load:
	$(PY) load.py --start $(START) --end $(END)

test:
	$(PY) test_ontology.py
	$(PY) test_wiki.py

serve:
	$(PY) app.py

wiki:
	$(PY) wiki/generate.py

wiki-eval:
	$(PY) wiki/eval.py

clean:
	rm -f aviation.db
	rm -rf __pycache__
