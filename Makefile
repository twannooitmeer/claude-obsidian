# obsidian-claude-wiki developer targets.
#
# `make test` runs every tests/test_*.py and tests/test_*.sh. Standard library
# only; Python 3.8 or later. CI runs it on Linux, macOS and Windows (Git Bash).

PYTHON ?= python3

.PHONY: test validate test-extras setup-mode clean-test-state help

help:
	@echo "Developer targets:"
	@echo "  make test              Every tests/test_*.py and tests/test_*.sh (hermetic)"
	@echo "  make validate          claude plugin validate . (needs the Claude Code CLI)"
	@echo "  make test-extras       The optional extras/dragonscale tests (Linux; needs flock)"
	@echo "  make setup-mode        Run bin/setup-mode.sh to pick a methodology mode"
	@echo "  make clean-test-state  Remove runtime lockfiles and caches from this checkout"
	@echo "  PYTHON=python make test  to use another interpreter"

test:
	@set -e; fail=0; \
	for t in tests/test_*.py; do \
	  echo "=== $$t ==="; \
	  $(PYTHON) "$$t" || fail=1; \
	done; \
	for t in tests/test_*.sh; do \
	  [ -f "$$t" ] || continue; \
	  echo "=== $$t ==="; \
	  bash "$$t" || fail=1; \
	done; \
	if [ $$fail -ne 0 ]; then echo ""; echo "Some tests failed."; exit 1; fi; \
	echo ""; echo "All tests passed."

validate:
	@claude plugin validate .

test-extras:
	@set -e; \
	for t in extras/dragonscale/tests/test_*.py; do echo "=== $$t ==="; $(PYTHON) "$$t"; done; \
	for t in extras/dragonscale/tests/test_*.sh; do echo "=== $$t ==="; bash "$$t"; done

setup-mode:
	@bash bin/setup-mode.sh

clean-test-state:
	@rm -f .vault-meta/.address.lock .vault-meta/.tiling.lock \
	      .vault-meta/.wiki-lock.meta .vault-meta/.wiki-lock.meta.held \
	      .vault-meta/tiling-cache.json .vault-meta/tiling-cache.*.tmp \
	      .vault-meta/transport.json .vault-meta/transport.*.tmp
	@rm -rf .vault-meta/locks/
	@rm -f .vault-meta/mode.json .vault-meta/mode.*.tmp .vault-meta/hook.log
	@echo "Runtime lockfiles and caches removed."
