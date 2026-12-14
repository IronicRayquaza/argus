ifeq ($(OS),Windows_NT)
  PYTHON := ../.venv/Scripts/python.exe
else
  PYTHON := $(shell if [ -x ../.venv/bin/python ]; then echo ../.venv/bin/python; else echo python3; fi)
endif

LIVE ?= 0
SYSTEM ?= ours
SPLIT ?= dev50
LIMIT ?= 0
RERUN_REASON ?=

LIVE_FLAG := $(if $(filter 1,$(LIVE)),--live,)
LIMIT_FLAG := $(if $(filter-out 0,$(LIMIT)),--limit $(LIMIT),)
REASON_FLAG := $(if $(strip $(RERUN_REASON)),--rerun-reason "$(RERUN_REASON)",)
SPLIT_LABEL := $(if $(filter-out 0,$(LIMIT)),$(SPLIT)_n$(LIMIT),$(SPLIT))

.PHONY: setup-db stop-db graph-dev graph eval-one eval stats verify

setup-db:
	$(PYTHON) -c "import os, pathlib, subprocess; store = pathlib.Path('..', '.hydradb', 'store').resolve(); store.mkdir(parents=True, exist_ok=True); tok = store.parent / 'auth-token'; tok.write_text('local-development-token-32-bytes\n', encoding='utf-8'); subprocess.run(['docker', 'rm', '-f', 'argus-hydradb'], stderr=subprocess.DEVNULL); subprocess.check_call(['docker', 'run', '-d', '--name', 'argus-hydradb', '-p', '127.0.0.1:7687:7687', '-p', '127.0.0.1:9090:9090', '-v', f'{store}:/data', '-v', f'{tok}:/run/secrets/auth-token:ro', '-e', 'CLOUD_PROVIDER=local', '-e', 'LOCAL_PATH=/data', '-e', 'GRAPH_NAMESPACE=default', '-e', 'GRAPH_ID=default', '-e', 'GRAPH_CELL_ID=cell-0', '-e', 'GRAPH_CELLS=cell-0', '-e', 'GRAPH_NODE_ID=node-0', '-e', 'GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:7687', '-e', 'GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:7687', '-e', 'GRAPH_AUTH_TOKEN_FILE=/run/secrets/auth-token', '-e', 'GRAPH_ALLOW_PLAINTEXT=true', '-e', 'RUST_LOG=warn', 'ghcr.io/hydra-db/hydradb:0.5.0'])"

stop-db:
	docker rm -f argus-hydradb

graph-dev:
	$(PYTHON) -c "import subprocess, sys; subprocess.check_call([sys.executable, '-m', 'benchmark.contract_nli', '--build-graph', '--split', 'dev'], cwd='..')"

graph:
	$(PYTHON) -c "import subprocess, sys; subprocess.check_call([sys.executable, '-m', 'benchmark.contract_nli', '--build-graph', '--split', 'all'], cwd='..')"

eval-one:
	$(PYTHON) -c "import subprocess, sys; cmd = [sys.executable, '-m', 'benchmark.contract_nli', '--eval', '--split', '$(SPLIT)', '--system', '$(SYSTEM)'] + ('$(LIVE_FLAG)'.split()) + ('$(LIMIT_FLAG)'.split()) + (['--rerun-reason', '$(RERUN_REASON)'] if '$(RERUN_REASON)'.strip() else []); subprocess.check_call(cmd, cwd='..')"

eval:
	$(PYTHON) -c "import subprocess, sys; systems = ('vector', 'hybrid', 'graph_off', 'same_budget', 'ours'); extra = (['--live'] if '$(LIVE)' == '1' else []) + (['--limit', '$(LIMIT)'] if '$(LIMIT)' != '0' else []) + (['--rerun-reason', '$(RERUN_REASON)'] if '$(RERUN_REASON)'.strip() else []); [subprocess.check_call([sys.executable, '-m', 'benchmark.contract_nli', '--eval', '--split', '$(SPLIT)', '--system', s, *extra], cwd='..') for s in systems]"
	$(MAKE) stats SPLIT=$(SPLIT) LIMIT=$(LIMIT)

stats:
	$(PYTHON) -c "import subprocess, sys; subprocess.check_call([sys.executable, '-m', 'benchmark.stats', '--split', '$(SPLIT_LABEL)'], cwd='..')"

verify:
	$(PYTHON) -c "import subprocess, sys; subprocess.check_call([sys.executable, '-m', 'benchmark.verify', '--split', '$(SPLIT_LABEL)'], cwd='..')"
