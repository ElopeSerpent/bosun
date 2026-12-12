# codex-companion — the only statuses this repo accepts (docs/RELEASE-BAR.md #1).
#
#   make check        offline: pytest -q + compileall + a --help smoke test. No port, no server.
#   make goldens      regenerate tests/golden/ from the PINNED v0, not from the package.
#   make equiv        v0 vs package over the fixture tree and the real rollouts (tests/equiv.sh).
#   make live-check   the live face against an app-server the target OWNS. Never :4500 — that is the
#                     runtime this room talks to, and a turn or a revert there is me, not the test.

PY         ?= python3
# System pytest first (Debian `python3-pytest`, installed 2026-12-12); a repo .venv is the fallback.
PYTEST     ?= $(shell command -v pytest >/dev/null 2>&1 && echo pytest || echo "$(PY) -m pytest")

# Upstream test client. Relative first (the checkout in the work dir), then the build this box
# actually has: /opt/codex/serpentina-codex/codex-rs/target/dev-small (measured 2026-12-12).
CODEX_APPSERVER_TEST_CLIENT ?= $(shell for p in ../codex/codex-rs/target/debug/codex-app-server-test-client \
                                   /opt/codex/serpentina-codex/codex-rs/target/dev-small/codex-app-server-test-client; \
                                   do [ -x "$$p" ] && { echo "$$p"; break; }; done)
CODEX_BIN  ?= /usr/local/bin/codex
LIVE_PORT  ?= 4222
LIVE_URL   := ws://127.0.0.1:$(LIVE_PORT)

.PHONY: check pytest compileall smoke goldens equiv live-check venv clean

check: pytest compileall smoke
	@echo 'check: green (offline; the live face is "make live-check")' 

pytest:
	$(PYTEST) -q

compileall:
	$(PY) -m compileall -q companion tests

smoke:
	@./bin/companion --help > /dev/null || { echo "smoke: --help failed"; exit 1; }
	@./bin/companion --json threads --limit 1 > /dev/null || { echo "smoke: --json threads failed"; exit 1; }
	@./bin/companion --json grep nomatch_zzzq > /dev/null; [ $$? -eq 2 ] || { echo "smoke: no-match must exit 2"; exit 1; }
	@echo "smoke: ok"

goldens:
	./tests/golden.sh

equiv:
	./tests/equiv.sh

venv:                                  # only needed on a box without python3-pytest
	$(PY) -m venv .venv && .venv/bin/pip install -q pytest

live-check:
	@if [ -z "$(CODEX_APPSERVER_TEST_CLIENT)" ] || [ ! -x "$(CODEX_APPSERVER_TEST_CLIENT)" ]; then \
	  echo "live-check: no test client; export CODEX_APPSERVER_TEST_CLIENT=<codex-app-server-test-client>"; exit 1; fi
	@echo "test client: $(CODEX_APPSERVER_TEST_CLIENT)"
	@echo "server:      $(LIVE_URL)   (never :4500 — that is this room's runtime)"
	"$(CODEX_APPSERVER_TEST_CLIENT)" serve --codex-bin "$(CODEX_BIN)" --listen $(LIVE_URL) --kill
	@sleep 3; T=$$(mktemp); \
	  echo "-- companion live"; \
	  CODEX_APP_SERVER_URL=$(LIVE_URL) COMPANION_TOKEN_FILE=$$T timeout 60 ./bin/companion live; \
	  echo "companion live -> rc $$?"; \
	  echo "-- reference client, same server"; \
	  timeout 60 "$(CODEX_APPSERVER_TEST_CLIENT)" --url $(LIVE_URL) model-list >/tmp/live-check-model-list.log 2>&1; \
	  echo "model-list     -> rc $$?  (log: /tmp/live-check-model-list.log)"; \
	  pkill -f 'listen ws://127.0.0.1:422[2]' || true; rm -f $$T

clean:
	rm -rf __pycache__ companion/__pycache__ tests/__pycache__ .pytest_cache
