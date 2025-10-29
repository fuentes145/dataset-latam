PY := ./.venv/bin/python
PIP := ./.venv/bin/pip

.PHONY: setup get-entities build enrich clean lint

setup:
	python -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PIP) install -r requirements.txt

get-entities:
	$(PY) scripts/get_entities.py --region both data/raw

build:
	$(PY) scripts/build_dataset.py --batch_size 40 --timeout 120

enrich:
	$(PY) scripts/enrich_facts.py --input data/processed/facts.csv --out_dir data/processed

clean:
	rm -f data/raw/*progress* data/raw/*partial* data/raw/*.log data/raw/*.pid
	rm -f data/processed/*progress* data/processed/*partial* data/processed/*.log data/processed/*.pid data/processed/*prev*

lint:
	@echo "No linters configurados; considere ruff/flake8."

