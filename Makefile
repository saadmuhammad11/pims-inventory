COMPOSE := docker compose

# Backend image runs as the host user so files it writes into the bind
# mount (e.g. Alembic revisions) are not owned by root.
export HOST_UID := $(shell id -u)
export HOST_GID := $(shell id -g)

.DEFAULT_GOAL := help
.PHONY: help up down migrate revision seed test lint lock logs ps eval-ai eval-area wheels postman api-test

help: ## Show this help
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

.env:
	cp .env.example .env
	@echo ">> Created .env from .env.example - change POSTGRES_PASSWORD before real use."

# Both stacks share the project name `pims`: starting development over a
# running production stack would replace its backend, scheduler and worker.
up: .env ## Build and start everything, wait until healthy
	@if [ -n "$$(docker ps -q --filter label=com.docker.compose.project=pims --filter label=com.docker.compose.service=web)" ]; then \
		echo ">> The production stack is running (started by ./run.sh). Stop it first: ./stop.sh"; \
		echo ">> To run tests while it is up, use the one-off containers described in CLAUDE.md."; \
		exit 1; \
	fi
	$(COMPOSE) up -d --build --renew-anon-volumes --wait
	@echo ">> Web: http://localhost:$${FRONTEND_PORT:-5173}  API docs: http://localhost:$${BACKEND_PORT:-8000}/api/v1/docs"

down: ## Stop everything (data volumes are kept)
	$(COMPOSE) down

migrate: ## Apply all Alembic migrations
	$(COMPOSE) exec -T backend alembic upgrade head

revision: ## Autogenerate a migration: make revision m="add assets table"
	@test -n "$(m)" || (echo 'usage: make revision m="message"' && exit 1)
	$(COMPOSE) exec -T backend alembic revision --autogenerate -m "$(m)"

seed: ## Load seed data (idempotent)
	$(COMPOSE) exec -T backend python -m app.scripts.seed

test: test-backend ## Run backend and frontend tests
	$(COMPOSE) exec -T frontend npm run typecheck
	$(COMPOSE) exec -T frontend npm test

test-backend: ## Backend tests, in their own database (docker-compose.test.yml), never the live one
	docker compose -f docker-compose.test.yml run --rm backend pytest $(args)
	docker compose -f docker-compose.test.yml down --volumes --remove-orphans

lint: ## Lint and format-check the backend
	$(COMPOSE) exec -T backend ruff check .
	$(COMPOSE) exec -T backend ruff format --check .

APITEST = docker compose -f docker-compose.apitest.yml

postman: ## Rebuild docs/postman/PAMS.postman_collection.json from the current source's OpenAPI document
	$(APITEST) run --rm --no-deps -T api python -m app.scripts.postman_collection > docs/postman/PAMS.postman_collection.json.new
	mv docs/postman/PAMS.postman_collection.json.new docs/postman/PAMS.postman_collection.json

api-test: postman ## Send every request in the Postman collection to a throw-away API and check each response against the OpenAPI document
	$(APITEST) run --rm newman; status=$$?; $(APITEST) down --volumes >/dev/null 2>&1; exit $$status

lock: ## Re-resolve backend/uv.lock after editing pyproject.toml
	$(COMPOSE) run --rm --no-deps backend uv lock

wheels: ## Fetch the largest Python packages ahead of a build (slow links; see backend/wheelhouse)
	@mkdir -p backend/wheelhouse
	docker run --rm -u "$$(id -u):$$(id -g)" \
		-v "$(CURDIR)/scripts/fetch_wheels.py:/work/scripts/fetch_wheels.py:ro" \
		-v "$(CURDIR)/backend/uv.lock:/work/backend/uv.lock:ro" \
		-v "$(CURDIR)/backend/wheelhouse:/work/backend/wheelhouse" \
		python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b python /work/scripts/fetch_wheels.py

eval-ai: ## Score AI auto-fill on test photos: make eval-ai dir=eval_data [args="--model x"]
	@test -n "$(dir)" || (echo 'usage: make eval-ai dir=<folder inside backend/> [args="..."]' && exit 1)
	$(COMPOSE) exec -T backend python -m app.scripts.eval_extraction $(dir) $(args)

eval-area: ## Score area-check analysis on labelled photos: make eval-area dir=eval_area [args="--model x"]
	@test -n "$(dir)" || (echo 'usage: make eval-area dir=<folder inside backend/> [args="..."]' && exit 1)
	$(COMPOSE) exec -T backend python -m app.scripts.eval_area_checks $(dir) $(args)

logs: ## Follow logs from all services
	$(COMPOSE) logs -f --tail=100

ps: ## Show service status
	$(COMPOSE) ps
