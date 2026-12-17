.PHONY: demo build-wiki build-docpacks agent-aldervane agent-northgate agent-halberd mcp test test-ui

PYTHON ?= .venv/bin/python
PIP ?= .venv/bin/pip
PORT ?= 8001
HOST ?= 127.0.0.1

.venv:
	python3 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt

build-docpacks: .venv
	$(PYTHON) -m docpacks.build_docpacks

build-wiki: .venv
	$(PYTHON) -m app.account_wiki.build

demo: .venv
	$(PYTHON) -m app.account_wiki.build
	$(PYTHON) scripts/run_demo.py

agent-aldervane: .venv
	PROFILE_PATH=deployments/aldervane/profile.yaml $(PYTHON) -m uvicorn embedded_agent.server:app --host $(HOST) --port 8101

agent-northgate: .venv
	PROFILE_PATH=deployments/northgate/profile.yaml $(PYTHON) -m uvicorn embedded_agent.server:app --host $(HOST) --port 8102

agent-halberd: .venv
	PROFILE_PATH=deployments/halberd/profile.yaml $(PYTHON) -m uvicorn embedded_agent.server:app --host $(HOST) --port 8103

mcp: .venv
	$(PYTHON) -m app.account_wiki.mcp_server

test: .venv
	$(PYTHON) -m pytest -v --ignore=tests/test_ui_playwright.py

test-ui: .venv
	$(PYTHON) -m pytest -v tests/test_ui_playwright.py
