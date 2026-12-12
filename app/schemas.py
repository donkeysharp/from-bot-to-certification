from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Message = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


class ChatRequest(BaseModel):
    stage: int = Field(ge=1, le=4)
    message: Message
    temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    # None means "use the default". An empty string means "no system prompt".
    system_prompt: str | None = Field(default=None, max_length=4000)


class Citation(BaseModel):
    uri: str
    score: float | None
    text: str | None


class ApiCall(BaseModel):
    name: str
    latency_ms: int


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


class Telemetry(BaseModel):
    model_id: str
    temperature: float
    stop_reason: str
    api_calls: list[ApiCall]
    total_latency_ms: int
    usage: Usage


class Finding(BaseModel):
    source: Literal["input", "output"]
    policy: str
    name: str
    action: str


class GuardrailResult(BaseModel):
    status: Literal["none", "masked", "blocked"]
    findings: list[Finding]


class ChatResponse(BaseModel):
    stage: int
    answer: str
    displayed_question: str
    citations: list[Citation]
    telemetry: Telemetry
    guardrail: GuardrailResult | None


class PreflightCheck(BaseModel):
    check: str
    ok: bool
    message: str
    hint: str = ""
