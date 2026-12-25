# Every local command in one place. Run `make help` to list them.
SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help
MAKEFLAGS += --no-print-directory

UV_VERSION := 0.14.0
UV := .tools/uv-venv/bin/uv
PY := api/.venv/bin
TF_VERSION := 1.17.3
TF := .tools/terraform
TF_PLATFORM := $(shell uname -s | tr A-Z a-z)_$(shell uname -m | sed 's/x86_64/amd64/; s/aarch64/arm64/')
SCAN := .tools/scan/bin
GITLEAKS := ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f
API_PORT := 5200
MOTO_PORT := 5300
WEB_ORIGIN := http://localhost:5173

# Modules that must stay at 100% branch coverage: money, dates, the total check, bill states,
# read limits and sign-in checks.
CORE := */receipt_lens/money.py,*/receipt_lens/dates.py,*/receipt_lens/total_check.py,*/receipt_lens/states.py,*/receipt_lens/limits.py,*/receipt_lens/auth.py

.PHONY: help install tools dev dev-mock lint fmt test coverage-core openapi fresh e2e design visual \
	visual-update lighthouse lambda lambda-check infra-check setup-check scan check check-fast \
	screenshots

help: ## List the targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-14s %s\n", $$1, $$2}'

$(UV):
	python3 -m venv .tools/uv-venv
	.tools/uv-venv/bin/pip install --quiet uv==$(UV_VERSION)

install: $(UV) ## Install Python and Node dependencies from the lock files
	$(UV) sync --project api --locked
	npm ci

# Terraform from HashiCorp's releases site, checked against its published SHA-256 sums.
$(TF):
	@mkdir -p .tools/terraform-dl
	curl -fsSL -o .tools/terraform-dl/tf.zip \
		https://releases.hashicorp.com/terraform/$(TF_VERSION)/terraform_$(TF_VERSION)_$(TF_PLATFORM).zip
	curl -fsSL -o .tools/terraform-dl/SHA256SUMS \
		https://releases.hashicorp.com/terraform/$(TF_VERSION)/terraform_$(TF_VERSION)_SHA256SUMS
	cd .tools/terraform-dl && awk -v want="terraform_$(TF_VERSION)_$(TF_PLATFORM).zip" \
		'$$2 == want { print $$1 "  tf.zip" }' SHA256SUMS | sha256sum --strict -c -
	python3 -c "import zipfile; zipfile.ZipFile('.tools/terraform-dl/tf.zip').extract('terraform', '.tools')"
	chmod +x $(TF)

$(SCAN)/checkov: tools/scanners.txt $(UV)
	$(UV) venv --quiet --allow-existing --python 3.14 .tools/scan
	$(UV) pip install --quiet --python .tools/scan/bin/python --require-hashes -r tools/scanners.txt
	@touch $@

tools: $(TF) $(SCAN)/checkov ## Terraform and the scanners, pinned, into .tools/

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
	$(PY)/ruff check api tests/bills tests/fonts tests/setup tests/live
	$(PY)/ruff format --check api tests/bills tests/fonts tests/setup tests/live
	$(PY)/mypy
	npm run lint --workspace web
	npm run format:check --workspace web
	npm run typecheck --workspace web
	npm run typecheck --workspace tests
	cd tests && npx prettier --check .

fmt: ## Format and auto-fix
	$(PY)/ruff check --fix api tests/bills tests/fonts tests/setup tests/live
	$(PY)/ruff format api tests/bills tests/fonts tests/setup tests/live
	$(TF) -chdir=infra fmt -recursive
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

lambda: ## Build api/build/lambda.zip for the arm64 Lambda runtime
	api/scripts/build_lambda.sh

lambda-check: ## Run the Lambda zip inside AWS's python3.14 Lambda image against moto (needs Docker)
	$(PY)/python api/scripts/lambda_image_check.py

infra-check: $(TF) $(SCAN)/checkov ## Terraform fmt, validate, tests on mock AWS, the CloudFront function, Checkov
	$(TF) -chdir=infra fmt -recursive -check
	$(TF) -chdir=infra init -backend=false -input=false >/dev/null
	$(TF) -chdir=infra validate
	$(TF) -chdir=infra test
	node --test infra/tests/
	$(SCAN)/checkov --config-file infra/.checkov.yaml

setup-check: ## Run setup/setup.sh and remove.sh with the AWS CLI against moto
	PATH="$$PWD/.tools/awscli/bin:$$PATH" $(PY)/pytest tests/setup -p no:cacheprovider

scan: $(SCAN)/checkov ## Secrets (gitleaks, whole history), shell, workflows and dependency audits
	docker run --rm --user "$$(id -u):$$(id -g)" -v "$$PWD:/repo:ro" -w /repo $(GITLEAKS) \
		git --redact --no-banner .
	$(SCAN)/shellcheck --severity=style setup/*.sh api/scripts/*.sh tests/e2e/*.sh tests/visual/*.sh
	PATH="$$PWD/$(SCAN):$$PATH" $(SCAN)/actionlint
	@mkdir -p api/build
	$(UV) export --project api --frozen --all-groups --no-emit-project --format requirements-txt \
		--quiet -o api/build/requirements-audit.txt
	@# GHSA-rr9w-vmjp-9cg9 (Pillow 13.0.0, no fixed release yet): a crash in ImageMath on a crafted
	@# TIFF. Not reachable: nothing uses ImageMath, and photo_check opens only JPEG, PNG and WebP,
	@# each with its own decoder (test_photo_check.py). Remove this when Pillow ships the fix.
	$(SCAN)/pip-audit --strict --disable-pip --require-hashes -r api/build/requirements-audit.txt \
		--ignore-vuln GHSA-rr9w-vmjp-9cg9
	npm audit --audit-level=moderate

check-fast: lint fresh test ## Lint, freshness and unit tests only

check: check-fast e2e design visual lighthouse lambda-check infra-check setup-check scan ## Everything, as CI runs it

screenshots: ## README screenshots from the mock build
	npm run screenshots --workspace tests
