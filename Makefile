# Every local command in one place. Run `make help` to list them.
SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help
MAKEFLAGS += --no-print-directory

UV_VERSION := 0.14.0
UV := .tools/uv-venv/bin/uv
PY := api/.venv/bin
API_PORT := 5200
MOTO_PORT := 5300
WEB_ORIGIN := http://localhost:5173

# Modules that must stay at 100% branch coverage: money, dates, the total check, bill states,
# read limits and sign-in checks.
CORE := */receipt_lens/money.py,*/receipt_lens/dates.py,*/receipt_lens/total_check.py,*/receipt_lens/states.py,*/receipt_lens/limits.py,*/receipt_lens/auth.py

.PHONY: help install dev dev-mock lint fmt test coverage-core openapi fresh e2e design visual \
	visual-update lighthouse check check-fast screenshots

help: ## List the targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-14s %s\n", $$1, $$2}'

$(UV):
	python3 -m venv .tools/uv-venv
	.tools/uv-venv/bin/pip install --quiet uv==$(UV_VERSION)

install: $(UV) ## Install Python and Node dependencies from the lock files
	$(UV) sync --project api --locked
	npm ci

dev: ## Run the app on this computer: local AWS stand-ins, the API, the worker and the website
	@test -x $(PY)/python || $(MAKE) install
	@$(PY)/python -m receipt_lens.local.server --port $(API_PORT) --moto-port $(MOTO_PORT) \
		--web-origin $(WEB_ORIGIN) --env-file web/.env.development.local & \
	backend=$$!; trap 'kill $$backend 2>/dev/null' EXIT; \
	for _ in $$(seq 60); do \
		curl -sf http://127.0.0.1:$(API_PORT)/api/health >/dev/null && break; sleep 0.5; \
	done; \
	npm run dev --workspace web

dev-mock: ## Run the website alone on mock data (no backend)
	npm run dev:mock --workspace web

lint: ## Ruff, mypy, ESLint, Prettier and TypeScript
	$(PY)/ruff check api tests/bills tests/fonts
	$(PY)/ruff format --check api tests/bills tests/fonts
	$(PY)/mypy
	npm run lint --workspace web
	npm run format:check --workspace web
	npm run typecheck --workspace web
	npm run typecheck --workspace tests
	cd tests && npx prettier --check .

fmt: ## Format and auto-fix
	$(PY)/ruff check --fix api tests/bills tests/fonts
	$(PY)/ruff format api tests/bills tests/fonts
	npm run format --workspace web
	cd tests && npx prettier --write .

test: ## Python tests with branch coverage, then the web unit tests
	$(PY)/pytest --cov --cov-report=term
	$(MAKE) coverage-core
	npm run test --workspace web

coverage-core: ## Fail unless the core modules have 100% branch coverage
	$(PY)/coverage report --include='$(CORE)' --fail-under=100

openapi: ## Write api/openapi.json from the code, then the web types from it
	$(PY)/python api/scripts/export_openapi.py
	npm run api-types --workspace web

fresh: ## Fail if api/openapi.json or the web types are out of date
	$(PY)/python api/scripts/export_openapi.py --check
	npm run api-types:check --workspace web

e2e: ## End-to-end tests of the whole app on this computer, at phone and desktop sizes
	npm run e2e --workspace tests

design: ## Design review: every screen and state on mock data, with axe and overflow checks
	npm run design --workspace tests

visual: ## Compare screenshots with the baselines, inside the Playwright container (needs Docker)
	npm run visual --workspace tests

visual-update: ## Make new screenshot baselines after an intended change; look at them before committing
	npm run visual:update --workspace tests

lighthouse: ## Lighthouse (mobile) on the production build served locally; fails below the targets
	@tests/e2e/serve.sh >/dev/null 2>&1 & stack=$$!; trap 'kill $$stack 2>/dev/null' EXIT; \
	for _ in $$(seq 120); do curl -sf http://127.0.0.1:4174/ >/dev/null && break; sleep 1; done; \
	cd tests && node lighthouse/run.ts

check-fast: lint fresh test ## Lint, freshness and unit tests only

check: check-fast e2e design visual lighthouse ## Everything, as CI runs it

screenshots: ## README screenshots from the mock build
	npm run screenshots --workspace tests
