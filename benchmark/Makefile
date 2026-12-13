PYTHON := ../.venv/Scripts/python.exe
LIVE ?= 0
SYSTEM ?= ours

.PHONY: setup-db stop-db dev-slice graph-dev graph dev-retrieval-check dev-eval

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

dev-slice:
	cd .. && .venv/Scripts/python.exe -m benchmark.runner --build-slice

graph-dev:
	cd .. && .venv/Scripts/python.exe -m benchmark.runner --build-graph --contracts dev200

graph:
	cd .. && .venv/Scripts/python.exe -m benchmark.runner --build-graph --contracts all

dev-retrieval-check:
	cd .. && .venv/Scripts/python.exe -m benchmark.runner --eval --split dev200 --system vector --retrieval-only
	cd .. && .venv/Scripts/python.exe -m benchmark.runner --eval --split dev200 --system hybrid --retrieval-only
	cd .. && .venv/Scripts/python.exe -m benchmark.runner --eval --split dev200 --system ours --retrieval-only

dev-eval:
	cd .. && .venv/Scripts/python.exe -m benchmark.runner --eval --split dev200 --system $(SYSTEM) $(if $(filter 1,$(LIVE)),--live,)
