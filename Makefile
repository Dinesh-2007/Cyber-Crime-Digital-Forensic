.PHONY: api web migrate seed test lint build up down

api:
	cd apps/api && uvicorn app.main:app --reload --port 8000

web:
	cd apps/web && npm run dev

migrate:
	cd apps/api && alembic upgrade head

seed:
	python scripts/seed_demo.py

test:
	cd apps/api && pytest

lint:
	cd apps/api && ruff check app tests
	cd apps/web && npm run lint

build:
	cd apps/web && npm run build

up:
	docker compose up --build

down:
	docker compose down
