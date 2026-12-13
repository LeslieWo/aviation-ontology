PY ?= python3
.PHONY: help demo load test serve clean

help:
	@echo "make demo    用自带小样例建库（10 班假航班，几秒钟）"
	@echo "make load    用 data/raw/ 里的 Kaggle 真实数据建库（默认 2015 年 1 月第一周）"
	@echo "             换日期：make load START=2015-03-01 END=2015-03-31"
	@echo "make test    跑测试"
	@echo "make serve   起界面 http://127.0.0.1:8920"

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
