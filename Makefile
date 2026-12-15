.PHONY: demo build-wiki mcp test

PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)
PORT ?= 8001

demo:
	@if [ ! -d .venv ]; then python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; fi
	@echo "[Account Wiki] Ingesting synthetic Aldervane corpus and building 7 cited wiki pages..."
	@.venv/bin/python -m app.account_wiki.build
	@echo "[Account Wiki] Launching UI at http://127.0.0.1:$(PORT)"
	@(sleep 1.5; if command -v open >/dev/null 2>&1; then open "http://127.0.0.1:$(PORT)"; elif command -v xdg-open >/dev/null 2>&1; then xdg-open "http://127.0.0.1:$(PORT)"; fi) &
	@.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port $(PORT)

build-wiki:
	$(PYTHON) -m app.account_wiki.build --force

mcp:
	$(PYTHON) -m app.account_wiki.mcp_server

test:
	$(PYTHON) -m pytest -v
