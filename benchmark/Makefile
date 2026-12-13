PYTHON := ../.venv/Scripts/python.exe
LIVE ?= 0
SYSTEM ?= ours
SPLIT ?= dev200
LIMIT ?= 0
RERUN_REASON ?=

LIVE_FLAG := $(if $(filter 1,$(LIVE)),--live,)
LIMIT_FLAG := $(if $(filter-out 0,$(LIMIT)),--limit $(LIMIT),)
REASON_FLAG := $(if $(strip $(RERUN_REASON)),--rerun-reason "$(RERUN_REASON)",)
SPLIT_LABEL := $(if $(filter-out 0,$(LIMIT)),$(SPLIT)_n$(LIMIT),$(SPLIT))

.PHONY: setup-db stop-db graph-dev graph eval-one eval stats verify

setup-db:
	powershell -NoProfile -Command "\
		New-Item -ItemType Directory -Force -Path ../.hydradb/store | Out-Null; \
		[System.IO.File]::WriteAllText((Resolve-Path ../.hydradb).Path + '\auth-token', 'local-development-token-32-bytes' + [Environment]::NewLine); \
		docker rm -f argus-hydradb 2>$$null | Out-Null; \
		docker run -d --name argus-hydradb \
			-p 127.0.0.1:7687:7687 -p 127.0.0.1:9090:9090 \
			-v (Resolve-Path ../.hydradb/store).Path + ':/data' \
			-v (Resolve-Path ../.hydradb/auth-token).Path + ':/run/secrets/auth-token:ro' \
			-e CLOUD_PROVIDER=local -e LOCAL_PATH=/data \
			-e GRAPH_NAMESPACE=default -e GRAPH_ID=default \
			-e GRAPH_CELL_ID=cell-0 -e GRAPH_CELLS=cell-0 -e GRAPH_NODE_ID=node-0 \
			-e GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:7687 \
			-e GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:7687 \
			-e GRAPH_AUTH_TOKEN_FILE=/run/secrets/auth-token \
			-e GRAPH_ALLOW_PLAINTEXT=true -e RUST_LOG=warn \
			ghcr.io/hydra-db/hydradb:0.5.0"

stop-db:
	docker rm -f argus-hydradb

graph-dev:
	cd .. && .venv/Scripts/python.exe -m benchmark.contract_nli --build-graph --split dev

graph:
	cd .. && .venv/Scripts/python.exe -m benchmark.contract_nli --build-graph --split all

eval-one:
	cd .. && .venv/Scripts/python.exe -m benchmark.contract_nli --eval --split $(SPLIT) --system $(SYSTEM) $(LIVE_FLAG) $(LIMIT_FLAG) $(REASON_FLAG)

eval:
	@for %%s in (vector hybrid graph_off same_budget ours) do ( \
		cd .. && .venv/Scripts/python.exe -m benchmark.contract_nli --eval --split $(SPLIT) --system %%s $(LIVE_FLAG) $(LIMIT_FLAG) $(REASON_FLAG) || exit /b 1 \
	)
	$(MAKE) stats SPLIT=$(SPLIT) LIMIT=$(LIMIT)

stats:
	cd .. && .venv/Scripts/python.exe -m benchmark.stats --split $(SPLIT_LABEL)

verify:
	cd .. && .venv/Scripts/python.exe -m benchmark.verify --split $(SPLIT_LABEL)
