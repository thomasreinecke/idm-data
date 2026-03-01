# Makefile
export PYTHONDONTWRITEBYTECODE=1

VENV = .venv

.PHONY: all install clean sync-idm check-volumes get-dml clear-data analyze-timestamps reset-state

all: install

install:
	@if [ ! -d "$(VENV)" ]; then \
		echo "🐍 Creating virtual environment..."; \
		python3 -m venv $(VENV); \
	fi
	@echo "🐍 Installing/Updating requirements..."; \
	$(VENV)/bin/pip install --upgrade pip; \
	$(VENV)/bin/pip install certifi; \
	CERT="$$( $(VENV)/bin/python -m certifi )"; \
	$(VENV)/bin/pip install -r requirements.txt --cert=$$CERT; \
	echo "✅ Installation complete."

clean:
	@echo "🧹 Cleaning up..."
	@find . -type d -name "__pycache__" -exec rm -rf {} +
	@rm -rf $(VENV)

sync-idm: install
	@echo "🚀 Starting IDM Data Synchronization (Presto -> Postgres)..."
	@REQUESTS_CA_BUNDLE="$(PWD)/presto-ca-bundle.pem" $(VENV)/bin/python main.py

check-volumes: install
	@echo "📊 Checking Remote Data Volumes..."
	@REQUESTS_CA_BUNDLE="$(PWD)/presto-ca-bundle.pem" $(VENV)/bin/python scripts/check_volumes.py

get-dml: install
	@echo "📜 Fetching Remote Table Definitions (Presto DML)..."
	@REQUESTS_CA_BUNDLE="$(PWD)/presto-ca-bundle.pem" $(VENV)/bin/python scripts/get_presto_dml.py

clear-data: install
	@echo "🗑️ Clearing all local database tables..."
	@$(VENV)/bin/python scripts/clear_data.py

analyze-timestamps: install
	@echo "⏱️ Analyzing Timestamp Distributions for Pagination..."
	@REQUESTS_CA_BUNDLE="$(PWD)/presto-ca-bundle.pem" $(VENV)/bin/python scripts/analyze_timestamps.py

reset-state: install
	@echo "🔄 Resetting Sync Pagination State (Data is kept intact)..."
	@$(VENV)/bin/python scripts/reset_state.py