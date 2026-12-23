.PHONY: help install generate run watch serve test smoke clean docker-up docker-down docker-logs

PYTHON ?= python

help:
	@echo "ShopPulse DataOps - Available Commands"
	@echo "  make install    - Install Python dependencies"
	@echo "  make generate   - Generate synthetic multi-source e-commerce data"
	@echo "  make run        - Run Bronze -> Silver -> Quality -> Gold pipeline"
	@echo "  make watch      - Continuous automated ingestion/pipeline loop"
	@echo "  make serve      - Start FastAPI server & interactive dashboard"
	@echo "  make test       - Run the full test suite"
	@echo "  make smoke      - Generate a small dataset and run the pipeline end-to-end"
	@echo "  make clean      - Reset generated data directories"
	@echo "  make docker-up  - Start containerized stack via Docker Compose"
	@echo "  make docker-down - Stop the containerized stack"

install:
	$(PYTHON) -m pip install -r requirements.txt

generate:
	$(PYTHON) -m src.orchestration.cli generate --orders 600 --events 1800

run:
	$(PYTHON) -m src.orchestration.cli run

watch:
	$(PYTHON) -m src.orchestration.cli watch --interval 30

serve:
	$(PYTHON) -m src.orchestration.cli serve --host 0.0.0.0 --port 8000

test:
	$(PYTHON) -m unittest discover -s tests -v

smoke:
	$(PYTHON) -m src.orchestration.cli generate --orders 100 --events 300
	$(PYTHON) -m src.orchestration.cli run

clean:
	$(PYTHON) -m src.orchestration.cli clean

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down

docker-logs:
	docker compose logs -f
