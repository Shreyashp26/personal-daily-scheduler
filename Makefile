PYTHON ?= python3
VENV   := .venv
BIN    := $(VENV)/bin

.PHONY: setup seed run test clean

setup:            ## create the virtualenv and install dependencies
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install -r requirements.txt

seed:             ## wipe scheduler.db and fill it with sample data
	$(BIN)/python backend/seed.py

run:              ## start the API (:8000) and the frontend (:5500)
	@echo "API      -> http://127.0.0.1:8000/docs"
	@echo "Frontend -> http://127.0.0.1:5500"
	@trap 'kill 0' INT TERM; \
	$(BIN)/uvicorn daylight.main:app --reload --app-dir backend --port 8000 & \
	$(PYTHON) -m http.server 5500 --directory frontend & \
	wait

test:             ## run the test suite
	$(BIN)/pytest -q

clean:
	rm -rf $(VENV) .pytest_cache scheduler.db
