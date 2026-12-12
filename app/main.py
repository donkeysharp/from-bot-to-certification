from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import bedrock, errors
from app.config import get_settings
from app.schemas import ChatRequest, ChatResponse, PreflightCheck
from app.stages import DEFAULT_SYSTEM_PROMPT, STAGES

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="From Bot to Certification")
# The app has no login, so only answer requests addressed to this machine.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.exception_handler(errors.AppError)
def handle_app_error(request: Request, exc: errors.AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"error": exc.to_dict()})


@app.exception_handler(RequestValidationError)
def handle_invalid_request(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    # The default body echoes the input, which could contain PII.
    fields = sorted({str(error["loc"][-1]) for error in exc.errors()})
    error = errors.AppError(
        "invalid_request",
        422,
        "Invalid request: " + ", ".join(fields),
        "Questions can have 1 to 2000 characters, system prompts up to 4000.",
    )
    return JSONResponse(status_code=error.status, content={"error": error.to_dict()})


@app.get("/api/config")
def read_config() -> dict:
    settings = get_settings()
    problems = []
    for stage in STAGES:
        if missing := settings.missing_for_stage(stage["id"]):
            problems.append(
                {"stage": stage["id"], **errors.config_missing(missing).to_dict()}
            )
    return {
        "model_id": settings.bedrock_model_id,
        "region": settings.aws_region,
        "default_system_prompt": DEFAULT_SYSTEM_PROMPT,
        "stages": STAGES,
        "problems": problems,
    }


@app.post("/api/chat")
def post_chat(request: ChatRequest) -> ChatResponse:
    return bedrock.chat(request)


@app.post("/api/preflight")
def post_preflight() -> list[PreflightCheck]:
    return bedrock.preflight()


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
