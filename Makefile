.PHONY: demo stop-demo test lint

demo:
	docker build -f deploy/Dockerfile -t argus-demo:latest .
	docker rm -f argus-demo 2>/dev/null || true
	docker run -d --name argus-demo --memory=512m --cpus=1 -p 127.0.0.1:8080:8000 argus-demo:latest

stop-demo:
	docker rm -f argus-demo

test:
	.venv/Scripts/pytest.exe -v

lint:
	.venv/Scripts/ruff.exe check core benchmark app tests
