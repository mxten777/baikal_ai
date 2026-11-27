import logging
import time
import uuid
from contextvars import ContextVar
from fastapi import FastAPI, Request, Depends
from fastapi.exceptions import RequestValidationError, HTTPException
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.config import get_settings
from app.auth import verify_api_key
from app.models import (
    ContentRequest, SummaryRequest, ClassifyRequest, InquiryRequest,
    SuccessResponse, ErrorResponse, MetaInfo, MarketingRequest, BrandProductMarketingRequest,
)
from app.provider import get_provider, LLMConfigError, LLMTimeoutError, LLMProviderError
from app.services import (
    generate_content, summarize_text, classify_text, analyze_inquiry,
    generate_marketing_content, generate_brand_product_content,
)

# ─── Context Var ─────────────────────────────────────────────────────────────
_request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

# ─── Logging ─────────────────────────────────────────────────────────────────
class RequestIdFilter(logging.Filter):
    def filter(self, record):
        record.request_id = _request_id_var.get("-")
        return True


settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s [%(request_id)s]: %(message)s",
)
for handler in logging.root.handlers:
    handler.addFilter(RequestIdFilter())

logger = logging.getLogger("baikal")

# ─── App ─────────────────────────────────────────────────────────────────────
app = FastAPI(title=settings.APP_NAME, version=settings.APP_VERSION, docs_url="/docs")


# ─── Middleware: request_id, structured log ───────────────────────────────────
@app.middleware("http")
async def request_middleware(request: Request, call_next):
    request_id = str(uuid.uuid4())
    _request_id_var.set(request_id)
    request.state.request_id = request_id
    request.state.start_time = time.monotonic()

    response = await call_next(request)

    duration_ms = round((time.monotonic() - request.state.start_time) * 1000)
    provider = getattr(request.state, "provider", None)
    model = getattr(request.state, "model", None)

    log_data = {
        "request_id": request_id,
        "method": request.method,
        "path": request.url.path,
        "status_code": response.status_code,
        "duration_ms": duration_ms,
    }
    if provider:
        log_data["provider"] = provider
    if model:
        log_data["model"] = model

    logger.info(" | ".join(f"{k}={v}" for k, v in log_data.items()))

    response.headers["X-Request-ID"] = request_id
    return response


# ─── Error Handlers ────────────────────────────────────────────────────────
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    if exc.status_code == 401:
        code, message = "UNAUTHORIZED", "유효하지 않은 API Key입니다."
    else:
        code, message = "HTTP_ERROR", str(exc.detail)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": {"code": code, "message": message},
            "meta": {"request_id": request_id},
        },
        headers={"X-Request-ID": request_id},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    errors = exc.errors()
    message = "; ".join(
        f"{' -> '.join(str(l) for l in e['loc'])}: {e['msg']}" for e in errors
    )
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "error": {"code": "VALIDATION_ERROR", "message": message},
            "meta": {"request_id": request_id},
        },
        headers={"X-Request-ID": request_id},
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    logger.error(f"Unhandled exception: {type(exc).__name__}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error": {"code": "INTERNAL_ERROR", "message": "서버 내부 오류가 발생했습니다."},
            "meta": {"request_id": request_id},
        },
        headers={"X-Request-ID": request_id},
    )


# ─── Helper ──────────────────────────────────────────────────────────────────
def _ok(data: dict, request: Request, provider: str = None, model: str = None) -> JSONResponse:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    meta = {"request_id": request_id}
    if provider:
        meta["provider"] = provider
    if model:
        meta["model"] = model
    return JSONResponse(
        content={"success": True, "data": data, "meta": meta},
        headers={"X-Request-ID": request_id},
    )


def _err(code: str, message: str, status_code: int, request: Request) -> JSONResponse:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "error": {"code": code, "message": message},
            "meta": {"request_id": request_id},
        },
        headers={"X-Request-ID": request_id},
    )


# ─── Health ───────────────────────────────────────────────────────────────────
@app.get("/health")
async def health(request: Request):
    return _ok(
        {"status": "ok", "service": settings.APP_NAME, "version": settings.APP_VERSION},
        request,
    )


# ─── Content ─────────────────────────────────────────────────────────────────
@app.post("/content")
async def content(req: ContentRequest, request: Request, _: str = Depends(verify_api_key)):
    try:
        provider = get_provider()
        request.state.provider = provider.provider_name
        request.state.model = provider.model_name
        result = await generate_content(req, provider)
        return _ok({"content": result}, request, provider.provider_name, provider.model_name)
    except LLMConfigError as e:
        return _err("LLM_NOT_CONFIGURED", str(e), 503, request)
    except LLMTimeoutError as e:
        return _err("LLM_TIMEOUT", str(e), 504, request)
    except LLMProviderError as e:
        return _err("LLM_PROVIDER_ERROR", str(e), 502, request)


# ─── Summary ─────────────────────────────────────────────────────────────────
@app.post("/summary")
async def summary(req: SummaryRequest, request: Request, _: str = Depends(verify_api_key)):
    try:
        provider = get_provider()
        request.state.provider = provider.provider_name
        request.state.model = provider.model_name
        result = await summarize_text(req, provider)
        return _ok({"summary": result}, request, provider.provider_name, provider.model_name)
    except LLMConfigError as e:
        return _err("LLM_NOT_CONFIGURED", str(e), 503, request)
    except LLMTimeoutError as e:
        return _err("LLM_TIMEOUT", str(e), 504, request)
    except LLMProviderError as e:
        return _err("LLM_PROVIDER_ERROR", str(e), 502, request)


# ─── Classify ────────────────────────────────────────────────────────────────
@app.post("/classify")
async def classify(req: ClassifyRequest, request: Request, _: str = Depends(verify_api_key)):
    try:
        provider = get_provider()
        request.state.provider = provider.provider_name
        request.state.model = provider.model_name
        result = await classify_text(req, provider)
        return _ok(result.model_dump(), request, provider.provider_name, provider.model_name)
    except LLMConfigError as e:
        return _err("LLM_NOT_CONFIGURED", str(e), 503, request)
    except LLMTimeoutError as e:
        return _err("LLM_TIMEOUT", str(e), 504, request)
    except LLMProviderError as e:
        return _err("LLM_PROVIDER_ERROR", str(e), 502, request)


# ─── Inquiry ─────────────────────────────────────────────────────────────────
@app.post("/inquiry")
async def inquiry(req: InquiryRequest, request: Request, _: str = Depends(verify_api_key)):
    try:
        provider = get_provider()
        request.state.provider = provider.provider_name
        request.state.model = provider.model_name
        result = await analyze_inquiry(req, provider)
        return _ok(result.model_dump(), request, provider.provider_name, provider.model_name)
    except LLMConfigError as e:
        return _err("LLM_NOT_CONFIGURED", str(e), 503, request)
    except LLMTimeoutError as e:
        return _err("LLM_TIMEOUT", str(e), 504, request)
    except LLMProviderError as e:
        return _err("LLM_PROVIDER_ERROR", str(e), 502, request)


# ─── Marketing ───────────────────────────────────────────────────────────────
@app.post("/marketing/generate")
async def marketing_generate(
    req: MarketingRequest | BrandProductMarketingRequest, request: Request, _: str = Depends(verify_api_key),
):
    try:
        provider = get_provider()
        request.state.provider = provider.provider_name
        request.state.model = provider.model_name
        if isinstance(req, BrandProductMarketingRequest):
            generated = await generate_brand_product_content(req, provider)
            content = generated.content
            brand = req.brand.name_ko or req.brand.name_en or ""
            usage = {
                "prompt_tokens": generated.prompt_tokens,
                "completion_tokens": generated.completion_tokens,
                "total_tokens": generated.total_tokens,
            }
        else:
            content = await generate_marketing_content(req, provider)
            brand = req.brand
            usage = None
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        return JSONResponse(
            content={
                "success": True,
                "content": content,
                "channel": req.channel,
                "metadata": {"brand": brand, "language": req.language},
                **({"usage": usage} if usage is not None else {}),
            },
            headers={"X-Request-ID": request_id},
        )
    except LLMConfigError as e:
        return _err("LLM_NOT_CONFIGURED", str(e), 503, request)
    except LLMTimeoutError as e:
        return _err("LLM_TIMEOUT", str(e), 504, request)
    except LLMProviderError as e:
        return _err("LLM_PROVIDER_ERROR", str(e), 502, request)
