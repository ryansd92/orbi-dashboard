.PHONY: setup dev demo build test firefox serve collect keychain mac-build
PYTHON := .venv/bin/python

setup:
	python3 -m venv .venv
	.venv/bin/pip install -r requirements-dev.lock
	.venv/bin/pip install --no-deps -e .
	npm ci --prefix frontend

dev:
	$(PYTHON) scripts/dev.py

demo:
	$(PYTHON) scripts/dev.py --demo

build:
	npm run build --prefix frontend

keychain:
	$(PYTHON) scripts/build_keychain.py
	$(PYTHON) scripts/build_log_keychain.py
	$(PYTHON) scripts/build_telegram_keychain.py

mac-build: build keychain
	$(PYTHON) scripts/launchd.py

test:
	.venv/bin/pytest -q
	npm run typecheck --prefix frontend

firefox:
	.venv/bin/playwright install firefox

serve:
	.venv/bin/orbi serve

collect:
	.venv/bin/orbi collect
