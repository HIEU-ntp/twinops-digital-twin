PYTHON ?= python3.11
BACKEND = backend
FRONTEND = frontend

.PHONY: help setup setup-backend setup-frontend dev backend frontend test test-backend test-frontend eval-ai build docker down logs clean assets-agv

help:
	@echo "TwinOps commands:"
	@echo "  make setup           Create backend venv and install frontend dependencies"
	@echo "  make dev             Run backend + frontend together (Ctrl+C stops both)"
	@echo "  make backend         Run FastAPI on :8000 with reload"
	@echo "  make frontend        Run Vite on :5173"
	@echo "  make test            Run backend and frontend tests"
	@echo "  make eval-ai         Run the simulation-only anomaly benchmark"
	@echo "  make build           Type-check and build the frontend"
	@echo "  make docker          Build and start Docker Compose stack (:8080 frontend, :8000 API)"
	@echo "  make down            Stop the Docker Compose stack"
	@echo "  make logs            Follow Docker Compose logs"
	@echo "  make clean           Stop Docker and remove local build artifacts/data"

setup: setup-backend setup-frontend

setup-backend:
	cd $(BACKEND) && $(PYTHON) -m venv .venv && .venv/bin/pip install -r requirements.txt

setup-frontend:
	cd $(FRONTEND) && npm install

dev:
	./scripts/dev.sh

backend:
	cd $(BACKEND) && .venv/bin/uvicorn app.main:app --reload --port 8000

frontend:
	cd $(FRONTEND) && npm run dev

test: test-backend test-frontend

test-backend:
	cd $(BACKEND) && .venv/bin/python -m pytest -q

test-frontend:
	cd $(FRONTEND) && npm test

eval-ai:
	cd $(BACKEND) && .venv/bin/python -m app.analytics.evaluation --output data/anomaly_evaluation.json

# Optional: convert Elephant myAGV STEP → STL if FreeCAD is installed.
# The dashboard uses a procedural myAGV base by default (no mesh required).
assets-agv:
	"/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd" scripts/convert_agv_step.py

build:
	cd $(FRONTEND) && npm run build

docker:
	docker compose up --build -d
	@echo "Frontend: http://localhost:8080"
	@echo "API docs: http://localhost:8000/docs"

down:
	docker compose down

logs:
	docker compose logs -f

clean:
	docker compose down -v 2>/dev/null || true
	rm -rf $(FRONTEND)/dist $(FRONTEND)/coverage $(BACKEND)/data
