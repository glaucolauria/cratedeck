# The quality gate. `check` is for a developer's terminal and may rewrite
# files; `ci` only verifies, and .github/workflows/check.yml runs its
# targets one per step, in this order, so the pipeline and a terminal
# cannot drift into checking different things.
#
# Two kinds of tools. The repository's own (pytest over tests/, semgrep,
# zizmor) run at an exact version through `uvx`. The app's run from their
# lockfiles: the gateway's through `uv` (gateway/uv.lock), the frontend's
# through pnpm (web/pnpm-lock.yaml). What a developer needs: `uv` and
# Node (web/.node-version); pnpm comes at its pinned version through npm.
.PHONY: install fmt fmt-check lint types test build security audit workflows \
	check ci clean run dev-gateway dev-web \
	cluster cluster-up cluster-seed cluster-down cluster-reset cluster-logs

# Tool versions, spelled once. UV_EXCLUDE_NEWER resolves everything uvx
# installs, the tools' own dependencies included, as of that date, so a
# run is reproducible and nothing younger than the cooldown gets in. It
# moves with the pins, by hand, in a `dependencies` pull request: at least
# 7 days before the day it is set, and after every pinned release.
# Dependabot cannot see these pins. It is passed to uvx only: the gateway
# holds its own cooldown in gateway/pyproject.toml, recorded in uv.lock.
PYTEST_VERSION = 9.2.0
SEMGREP_VERSION = 1.185.0
ZIZMOR_VERSION = 1.32.0
PNPM_VERSION = 12.24.0
UV_EXCLUDE_NEWER = 2026-11-17T00:00:00Z
# The tools' Python, fixed so that it does not follow whichever is newest
# on the machine: semgrep needs wheels that a new Python may not have yet.
# The gateway runs on its own (gateway/.python-version).
TOOLS_PYTHON = 3.14
UVX = UV_EXCLUDE_NEWER=$(UV_EXCLUDE_NEWER) uvx --python $(TOOLS_PYTHON)

# The gateway, from its lockfile; `env -u` so that a UV_EXCLUDE_NEWER in
# the developer's environment cannot disagree with the one in uv.lock.
UV = env -u UV_EXCLUDE_NEWER uv --directory gateway
GATEWAY = $(UV) run --locked
# The frontend, through pnpm at its pinned version (web/package.json's
# packageManager says the same).
PNPM = npm exec --yes --package=pnpm@$(PNPM_VERSION) -- pnpm --dir web

# The repository's own tests: the agent harness hooks and the repository's
# structure (tests/harness), and the development cluster's files
# (tests/dev). Caches go under .cache/, like every tool's.
PYTEST = $(UVX) --from pytest==$(PYTEST_VERSION) pytest \
	-o "pythonpath=.claude/hooks dev" \
	-o cache_dir=.cache/pytest \
	-p no:legacypath \
	tests

# Static analysis, blocking (`--error`). The rule packs come from the
# registry at run time, unpinned (SECURITY.md, "Known limits"). Only files
# git tracks are scanned, so neither node_modules nor a build is.
SEMGREP = XDG_CONFIG_HOME=$(CURDIR)/.cache \
	$(UVX) --from semgrep==$(SEMGREP_VERSION) semgrep scan \
	--config=p/python \
	--config=p/typescript \
	--config=p/javascript \
	--config=p/react \
	--config=p/secrets \
	--config=p/security-audit \
	--config=p/cwe-top-25 \
	--config=p/owasp-top-ten \
	--config=p/ci \
	--metrics=off \
	--error \
	.github .claude .agents dev gateway web tests

# GitHub Actions workflows and dependabot.yml, audited for the supply-chain
# mistakes semgrep does not model (template injection, excessive
# permissions, unpinned actions, credential persistence). Online audits run
# when GH_TOKEN is set (CI sets it); without it, offline ones only.
ZIZMOR = $(UVX) --from zizmor==$(ZIZMOR_VERSION) zizmor --persona regular .

# Exactly what the lockfiles say; a lockfile out of date fails here.
install:
	$(UV) sync --locked
	$(PNPM) install --frozen-lockfile

fmt:
	$(GATEWAY) ruff format .
	$(GATEWAY) ruff check --fix .
	$(PNPM) fmt

fmt-check:
	$(GATEWAY) ruff format --check .
	$(PNPM) fmt:check

lint:
	$(GATEWAY) ruff check .
	$(PNPM) lint

types:
	$(GATEWAY) mypy
	$(PNPM) types

test:
	$(PYTEST)
	$(GATEWAY) pytest
	$(PNPM) test

# The frontend's build, into the gateway's static folder.
build:
	$(PNPM) build

security:
	$(SEMGREP)

# Known vulnerabilities in what the lockfiles install. The gateway itself
# is not on PyPI, hence --skip-editable.
audit:
	$(GATEWAY) pip-audit --skip-editable
	$(PNPM) audit --audit-level moderate

workflows:
	$(ZIZMOR)

check: install fmt lint types test build security audit workflows

ci: install fmt-check lint types test build security audit workflows

# The app on http://127.0.0.1:8080, against the development cluster
# (`make cluster`): the build served by the gateway.
run: build dev-gateway

# While working on the frontend: `make dev-gateway` in one terminal,
# `make dev-web` in another, then http://127.0.0.1:5173.
dev-gateway:
	$(GATEWAY) python -m cratedeck_gateway --config cratedeck.dev.toml

dev-web:
	$(PNPM) dev

clean:
	rm -rf .cache

# The development cluster: two CrateDB nodes with synthetic data
# (dev/compose.yaml, docs/dev-cluster.md). Not part of the gate. COMPOSE
# can be overridden, e.g. `make cluster COMPOSE="podman compose"`.
COMPOSE ?= docker compose
DEV_COMPOSE = $(COMPOSE) -f dev/compose.yaml -p cratedeck-dev

cluster: cluster-up cluster-seed

# CrateDB refuses to start on a host whose vm.max_map_count is below
# 262144. Linux and WSL show it in /proc; elsewhere there is nothing to read.
cluster-up:
	@limit=$$(cat /proc/sys/vm/max_map_count 2>/dev/null || echo 262144); \
	if [ "$$limit" -lt 262144 ]; then \
		echo "vm.max_map_count is $$limit; CrateDB needs 262144:"; \
		echo "  sudo sysctl -w vm.max_map_count=262144"; \
		echo "(docs/dev-cluster.md, \"Requirements\")"; \
		exit 1; \
	fi
	$(DEV_COMPOSE) up -d

cluster-seed:
	python3 -I dev/seed.py

cluster-down:
	$(DEV_COMPOSE) down

cluster-reset:
	$(DEV_COMPOSE) down --volumes

cluster-logs:
	$(DEV_COMPOSE) logs --tail=100
