# The quality gate. `check` is for a developer's terminal and may rewrite
# files; `ci` only verifies, and .github/workflows/check.yml runs its
# targets one per step, in this order, so the pipeline and a terminal
# cannot drift into checking different things.
#
# Every tool runs at an exact version through `uvx`, so nothing here needs
# a virtualenv or a global install, only `uv` (one binary). A pin moves in
# a `dependencies` pull request, like any other dependency. The app's own
# targets (install, fmt, lint, types, build) arrive with the app's stack.
.PHONY: test security workflows check ci clean \
	cluster cluster-up cluster-seed cluster-down cluster-reset cluster-logs

# Tool versions, spelled once. UV_EXCLUDE_NEWER resolves everything uvx
# installs, the tools' own dependencies included, as of that date, so a
# run is reproducible and nothing younger than the cooldown gets in. It
# moves with the pins, by hand, in a `dependencies` pull request: at least
# 7 days before the day it is set, and after every pinned release.
# Dependabot cannot see these pins.
PYTEST_VERSION = 9.2.0
SEMGREP_VERSION = 1.185.0
ZIZMOR_VERSION = 1.32.0
export UV_EXCLUDE_NEWER = 2026-11-17T00:00:00Z

# The repository's own tests: the agent harness hooks and the repository's
# structure (tests/harness), and the development cluster's files
# (tests/dev). Caches go under .cache/, like every tool's.
PYTEST = uvx --from pytest==$(PYTEST_VERSION) pytest \
	-o "pythonpath=.claude/hooks dev" \
	-o cache_dir=.cache/pytest \
	-p no:legacypath \
	tests

# Static analysis, blocking (`--error`). The rule packs come from the
# registry at run time, unpinned (SECURITY.md, "Known limits"). Add the
# app's directories and packs (p/javascript, p/typescript) when it lands.
SEMGREP = XDG_CONFIG_HOME=$(CURDIR)/.cache \
	uvx --from semgrep==$(SEMGREP_VERSION) semgrep scan \
	--config=p/python \
	--config=p/secrets \
	--config=p/security-audit \
	--config=p/cwe-top-25 \
	--config=p/owasp-top-ten \
	--config=p/ci \
	--metrics=off \
	--error \
	.github .claude .agents dev tests

# GitHub Actions workflows and dependabot.yml, audited for the supply-chain
# mistakes semgrep does not model (template injection, excessive
# permissions, unpinned actions, credential persistence). Online audits run
# when GH_TOKEN is set (CI sets it); without it, offline ones only.
ZIZMOR = uvx --from zizmor==$(ZIZMOR_VERSION) zizmor --persona regular .

test:
	$(PYTEST)

security:
	$(SEMGREP)

workflows:
	$(ZIZMOR)

check: test security workflows

ci: test security workflows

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
