from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .samples import extract_pdf_text
from .service import (
    MAX_UPLOAD_BYTES,
    ArgusService,
    PayloadTooLargeError,
    RateLimitExceededError,
    SpendCapExceededError,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
FRONTEND_OUT_DIR = Path(__file__).resolve().parent.parent / "frontend" / "out"
MAX_PDF_UPLOAD_BYTES = 2_000_000


class UploadJsonRequest(BaseModel):
    title: str = ""
    text: str


class ReportRequest(BaseModel):
    live: bool = False


class AskRequest(BaseModel):
    question: str
    live: bool = True


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def create_app(service: ArgusService | None = None) -> FastAPI:
    """Construct the Argus FastAPI application with an optional injected service."""

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        owns = False
        if getattr(fastapi_app.state, "service", None) is None:
            fastapi_app.state.service = ArgusService()
            owns = True
        try:
            yield
        finally:
            if owns and getattr(fastapi_app.state, "service", None) is not None:
                fastapi_app.state.service.close()

    fastapi_app = FastAPI(
        title="Argus — Graph-Augmented Agreement Review",
        version="0.1.0",
        lifespan=lifespan,
    )
    if service is not None:
        fastapi_app.state.service = service

    def _svc(request: Request) -> ArgusService:
        return request.app.state.service

    @fastapi_app.get("/healthz")
    async def healthz(request: Request) -> dict[str, Any]:
        return _svc(request).health_status()

    @fastapi_app.get("/api/agreements")
    async def list_agreements(request: Request) -> dict[str, Any]:
        return {"agreements": _svc(request).list_agreements()}

    @fastapi_app.get("/api/agreements/{agreement_id}")
    async def get_agreement(agreement_id: str, request: Request) -> dict[str, Any]:
        try:
            return _svc(request).get_agreement_detail(agreement_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.post("/api/agreements/upload")
    async def upload_agreement(request: Request) -> dict[str, Any]:
        content_type = request.headers.get("content-type", "").lower()
        title = ""
        raw_text = ""

        if "multipart/form-data" in content_type:
            form = await request.form()
            title = str(form.get("title") or "").strip()
            uploaded = form.get("file")
            if uploaded is not None and hasattr(uploaded, "read"):
                raw_bytes = await uploaded.read()
                filename = str(getattr(uploaded, "filename", "") or "")
                is_pdf = filename.lower().endswith(".pdf") or raw_bytes.lstrip().startswith(b"%PDF")
                limit = MAX_PDF_UPLOAD_BYTES if is_pdf else MAX_UPLOAD_BYTES
                if len(raw_bytes) > limit:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds {limit} byte limit.",
                    )
                if is_pdf:
                    try:
                        raw_text = extract_pdf_text(raw_bytes)
                    except ValueError as exc:
                        raise HTTPException(status_code=400, detail=str(exc)) from exc
                else:
                    raw_text = raw_bytes.decode("utf-8", errors="replace")
                if not title and filename:
                    title = Path(filename).stem
            else:
                raw_text = str(form.get("text") or "")
        else:
            try:
                body = await request.json()
            except Exception as exc:
                raise HTTPException(status_code=400, detail="Invalid JSON payload.") from exc
            parsed_req = UploadJsonRequest.model_validate(body)
            title = parsed_req.title
            raw_text = parsed_req.text

        try:
            item = _svc(request).upload_agreement(title=title, raw_text=raw_text)
            return {"agreement": item}
        except PayloadTooLargeError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @fastapi_app.post("/api/agreements/{agreement_id}/report")
    async def run_report(
        agreement_id: str,
        request: Request,
        body: ReportRequest | None = None,
    ) -> dict[str, Any]:
        req = body or ReportRequest()
        try:
            return _svc(request).run_report(
                agreement_id,
                live=req.live,
                client_ip=_client_ip(request),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (RateLimitExceededError, SpendCapExceededError) as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc

    @fastapi_app.post("/api/agreements/{agreement_id}/report/{hypothesis_id}")
    async def run_report_item(
        agreement_id: str,
        hypothesis_id: str,
        request: Request,
        body: ReportRequest | None = None,
    ) -> dict[str, Any]:
        req = body if body is not None else ReportRequest(live=True)
        try:
            return _svc(request).run_report_item(
                agreement_id,
                hypothesis_id,
                live=req.live,
                client_ip=_client_ip(request),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (RateLimitExceededError, SpendCapExceededError) as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc

    @fastapi_app.post("/api/agreements/{agreement_id}/ask")
    async def ask_question(
        agreement_id: str,
        body: AskRequest,
        request: Request,
    ) -> dict[str, Any]:
        try:
            return _svc(request).ask_question(
                agreement_id,
                body.question,
                live=body.live,
                client_ip=_client_ip(request),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (RateLimitExceededError, SpendCapExceededError) as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc

    @fastapi_app.post("/api/agreements/{agreement_id}/compare")
    async def compare_question(
        agreement_id: str,
        body: AskRequest,
        request: Request,
    ) -> dict[str, Any]:
        try:
            return _svc(request).compare_question(
                agreement_id,
                body.question,
                live=body.live,
                client_ip=_client_ip(request),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (RateLimitExceededError, SpendCapExceededError) as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc

    @fastapi_app.get("/api/benchmark")
    async def benchmark_results(request: Request) -> dict[str, Any]:
        return _svc(request).get_benchmark_results()

    @fastapi_app.get("/api/verify")
    async def verify_parity(request: Request) -> JSONResponse:
        result = _svc(request).verify_parity()
        status_code = 500 if result.get("status") == "fail" else 200
        return JSONResponse(status_code=status_code, content=result)

    if STATIC_DIR.exists():
        fastapi_app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

        @fastapi_app.get("/workbench")
        async def serve_workbench() -> FileResponse:
            return FileResponse(STATIC_DIR / "index.html")

    frontend_index = FRONTEND_OUT_DIR / "index.html"
    if frontend_index.exists():
        next_assets = FRONTEND_OUT_DIR / "_next"
        if next_assets.exists():
            fastapi_app.mount("/_next", StaticFiles(directory=str(next_assets)), name="next_assets")

        logo_assets = FRONTEND_OUT_DIR / "argus-logo"
        if logo_assets.exists():
            fastapi_app.mount(
                "/argus-logo",
                StaticFiles(directory=str(logo_assets)),
                name="logo_assets",
            )
            favicon_ico = logo_assets / "favicon.ico"
            if favicon_ico.exists():

                @fastapi_app.get("/favicon.ico", include_in_schema=False)
                async def serve_favicon() -> FileResponse:
                    return FileResponse(favicon_ico)

        @fastapi_app.get("/")
        async def serve_index() -> FileResponse:
            return FileResponse(frontend_index)

        playground_index = FRONTEND_OUT_DIR / "playground" / "index.html"
        if playground_index.exists():

            @fastapi_app.get("/playground")
            @fastapi_app.get("/playground/")
            async def serve_playground() -> FileResponse:
                return FileResponse(playground_index)

        benchmark_index = FRONTEND_OUT_DIR / "benchmark" / "index.html"
        if benchmark_index.exists():

            @fastapi_app.get("/benchmark")
            @fastapi_app.get("/benchmark/")
            async def serve_benchmark_page() -> FileResponse:
                return FileResponse(benchmark_index)
    elif STATIC_DIR.exists():

        @fastapi_app.get("/")
        async def serve_index() -> FileResponse:
            return FileResponse(STATIC_DIR / "index.html")

    return fastapi_app


app = create_app()
