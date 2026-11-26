# OwnBand — common tasks. Run `make help`.
PY ?= uv run
.DEFAULT_GOAL := help

help:            ## list targets
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS=":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

install:         ## create the virtual env with dev + coach extras
	uv sync --all-extras

sync:            ## pull history from the band over Bluetooth (default 600 s max)
	$(PY) ownband sync

live:            ## real-time heart rate from the band
	$(PY) ownband live

analyze:         ## raw frames -> data/export/*.json
	$(PY) ownband analyze

serve:           ## dashboard + data + Coach API on http://127.0.0.1:8799
	$(PY) ownband serve

sample:          ## regenerate the synthetic sample data in dashboard/sample/
	$(PY) python scripts/make_sample.py

models:          ## download the PhysioNet sleep-accel dataset and train the stage model
	./scripts/get_physionet.sh
	uv run --extra train ownband train-stages

test:            ## run tests
	$(PY) pytest -q

lint:            ## ruff
	$(PY) ruff check src tests scripts

deploy:          ## copy app + data to your own server (see docs/self-hosting.md)
	./deploy/deploy.sh

.PHONY: help install sync live analyze serve sample models test lint deploy
