.PHONY: help lint format test cov run clean install pre-commit-install

help:
	@echo "XScrapper Makefile"
	@echo ""
	@echo "Available targets:"
	@echo "  make install          - Install dependencies (including dev)"
	@echo "  make pre-commit-install - Install pre-commit hooks"
	@echo "  make lint             - Run ruff, mypy, and bandit"
	@echo "  make format           - Run ruff format"
	@echo "  make test             - Run pytest"
	@echo "  make cov              - Run pytest with coverage"
	@echo "  make run              - Run the pipeline once"
	@echo "  make clean            - Clean cache files"

install:
	pip install -e ".[dev]"
	playwright install chromium

pre-commit-install:
	pre-commit install

lint:
	ruff check src/
	ruff format --check src/
	mypy src/
	bandit -r src/

format:
	ruff check src/ --fix
	ruff format src/

test:
	pytest tests/ -v

cov:
	pytest tests/ --cov=src --cov-report=html --cov-report=term

run:
	python main.py --run-now

clean:
	rm -rf .pytest_cache/
	rm -rf .ruff_cache/
	rm -rf .mypy_cache/
	rm -rf __pycache__/
	rm -rf src/__pycache__/
	rm -rf tests/__pycache__/
	rm -rf htmlcov/
	rm -rf .coverage
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
