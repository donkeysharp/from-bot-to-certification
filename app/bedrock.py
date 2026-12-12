import threading
import time
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app import errors
from app.config import Settings, get_settings
from app.schemas import (
    ApiCall,
    ChatRequest,
    ChatResponse,
    Citation,
    Finding,
    GuardrailResult,
    PreflightCheck,
    Telemetry,
    Usage,
)
from app.stages import DEFAULT_SYSTEM_PROMPT, LEAVE_QUESTION

MAX_TOKENS = 600
RETRIEVED_CHUNKS = 3
# Conservative cap on the search query. The model still gets the full question.
MAX_QUERY_CHARS = 1000

_client_lock = threading.Lock()


@lru_cache
def _build_client(service: str):
    settings = get_settings()
    session = boto3.Session(
        profile_name=settings.aws_profile or None, region_name=settings.aws_region
    )
    return session.client(
        service,
        config=Config(
            connect_timeout=5,
            read_timeout=45,
            retries={"total_max_attempts": 2, "mode": "standard"},
        ),
    )


def get_client(service: str):
    with _client_lock:
        return _build_client(service)


def reset_clients() -> None:
    with _client_lock:
        _build_client.cache_clear()


def _call(service: str, operation: str, **kwargs) -> tuple[dict, ApiCall]:
    """Call AWS, time it, and turn any failure into an AppError."""
    started = time.perf_counter()
    try:
        response = getattr(get_client(service), operation)(**kwargs)
    except (BotoCoreError, ClientError) as exc:
        error = errors.from_aws(exc, operation)
        if error.code == "credentials":
            # A new sign-in is then picked up without restarting the app.
            reset_clients()
        raise error from exc
    elapsed = round((time.perf_counter() - started) * 1000)
    return response, ApiCall(name=operation, latency_ms=elapsed)


def retrieve(settings: Settings, question: str) -> tuple[list[Citation], ApiCall]:
    response, api_call = _call(
        "bedrock-agent-runtime",
        "retrieve",
        knowledgeBaseId=settings.knowledge_base_id,
        retrievalQuery={"text": question[:MAX_QUERY_CHARS]},
        retrievalConfiguration={
            "vectorSearchConfiguration": {"numberOfResults": RETRIEVED_CHUNKS}
        },
    )
    citations = [
        Citation(
            uri=result.get("location", {}).get("s3Location", {}).get("uri", "unknown"),
            score=result.get("score"),
            text=result.get("content", {}).get("text", ""),
        )
        for result in response.get("retrievalResults", [])
    ]
    return citations, api_call


def build_context(citations: list[Citation]) -> str:
    if not citations:
        body = "No relevant documents were found."
    else:
        body = "\n\n".join(
            f"[Document {index}]\n{citation.text}"
            for index, citation in enumerate(citations, start=1)
        )
    return f"<context>\n{body}\n</context>\n\nEmployee question:"


def build_converse_request(
    settings: Settings,
    question: str,
    *,
    temperature: float,
    system_prompt: str = "",
    context: str | None = None,
    guarded: bool = False,
    max_tokens: int = MAX_TOKENS,
) -> dict:
    content: list[dict] = []
    if context is not None:
        content.append({"text": context})
    if guarded:
        # Focuses the input checks on what the user typed, not on our context.
        content.append({"guardContent": {"text": {"text": question}}})
    else:
        content.append({"text": question})

    request: dict = {
        "modelId": settings.bedrock_model_id,
        "messages": [{"role": "user", "content": content}],
        "inferenceConfig": {"maxTokens": max_tokens, "temperature": temperature},
    }
    if system_prompt.strip():
        request["system"] = [{"text": system_prompt}]
    if guarded:
        request["guardrailConfig"] = {
            "guardrailIdentifier": settings.guardrail_id,
            "guardrailVersion": settings.guardrail_version,
            "trace": "enabled",
        }
    return request


def extract_answer(response: dict) -> str:
    blocks = response.get("output", {}).get("message", {}).get("content", [])
    answer = "\n".join(block["text"] for block in blocks if "text" in block).strip()
    return answer or "(The model returned no text.)"


def _assessment_findings(source: str, assessment: dict) -> list[Finding]:
    """List what a guardrail acted on. Never includes the matched text."""
    topics = assessment.get("topicPolicy", {}).get("topics", [])
    filters = assessment.get("contentPolicy", {}).get("filters", [])
    words = assessment.get("wordPolicy", {})
    sensitive = assessment.get("sensitiveInformationPolicy", {})

    candidates = [
        *(("topic", item.get("name"), item) for item in topics),
        *(("content", item.get("type"), item) for item in filters),
        *(("word", "Custom word", item) for item in words.get("customWords", [])),
        *(
            ("word", item.get("type"), item)
            for item in words.get("managedWordLists", [])
        ),
        *(("pii", item.get("type"), item) for item in sensitive.get("piiEntities", [])),
        *(("pii", item.get("name"), item) for item in sensitive.get("regexes", [])),
    ]
    return [
        Finding(
            source=source, policy=policy, name=name or "unknown", action=item["action"]
        )
        for policy, name, item in candidates
        if item.get("action") in {"BLOCKED", "ANONYMIZED"}
    ]


def parse_guardrail(response: dict, question: str) -> tuple[GuardrailResult, str]:
    """Return the guardrail result and the question with any PII masked."""
    trace = response.get("trace", {}).get("guardrail", {})
    input_assessments = list(trace.get("inputAssessment", {}).values())
    output_assessments = [
        item for group in trace.get("outputAssessments", {}).values() for item in group
    ]

    findings: list[Finding] = []
    for assessment in input_assessments:
        findings += _assessment_findings("input", assessment)
    for assessment in output_assessments:
        findings += _assessment_findings("output", assessment)

    # The trace holds the original PII, so it is used here and then dropped.
    matches: dict[str, str] = {}
    for assessment in input_assessments:
        sensitive = assessment.get("sensitiveInformationPolicy", {})
        for item in sensitive.get("piiEntities", []) + sensitive.get("regexes", []):
            if item.get("match"):
                matches[item["match"]] = item.get("type") or item.get("name") or "PII"
    masked_question = question
    for match in sorted(matches, key=len, reverse=True):
        masked_question = masked_question.replace(match, "{" + matches[match] + "}")

    actions = {finding.action for finding in findings}
    if "BLOCKED" in actions:
        status = "blocked"
    elif "ANONYMIZED" in actions:
        status = "masked"
    elif response.get("stopReason") == "guardrail_intervened":
        # Intervened for a policy this parser does not know. Fail closed.
        status = "blocked"
    else:
        status = "none"
    return GuardrailResult(status=status, findings=findings), masked_question


def chat(request: ChatRequest) -> ChatResponse:
    settings = get_settings()
    if missing := settings.missing_for_stage(request.stage):
        raise errors.config_missing(missing)

    started = time.perf_counter()
    api_calls: list[ApiCall] = []
    citations: list[Citation] = []
    context = None
    if request.stage >= 3:
        citations, api_call = retrieve(settings, request.message)
        api_calls.append(api_call)
        context = build_context(citations)

    system_prompt = ""
    if request.stage >= 2:
        system_prompt = (
            DEFAULT_SYSTEM_PROMPT
            if request.system_prompt is None
            else request.system_prompt
        )

    guarded = request.stage == 4
    response, api_call = _call(
        "bedrock-runtime",
        "converse",
        **build_converse_request(
            settings,
            request.message,
            temperature=request.temperature,
            system_prompt=system_prompt,
            context=context,
            guarded=guarded,
        ),
    )
    api_calls.append(api_call)

    guardrail = None
    question = request.message
    if guarded:
        guardrail, question = parse_guardrail(response, request.message)
        if guardrail.status == "blocked":
            # The chunks may hold exactly what the guardrail just blocked.
            citations = [
                citation.model_copy(update={"text": None}) for citation in citations
            ]

    usage = response.get("usage", {})
    return ChatResponse(
        stage=request.stage,
        answer=extract_answer(response),
        displayed_question=question,
        citations=citations,
        telemetry=Telemetry(
            model_id=settings.bedrock_model_id,
            temperature=request.temperature,
            stop_reason=response.get("stopReason", "unknown"),
            api_calls=api_calls,
            total_latency_ms=round((time.perf_counter() - started) * 1000),
            usage=Usage(
                input_tokens=usage.get("inputTokens", 0),
                output_tokens=usage.get("outputTokens", 0),
                total_tokens=usage.get("totalTokens", 0),
            ),
        ),
        guardrail=guardrail,
    )


def _check_credentials(settings: Settings) -> str:
    _call("sts", "get_caller_identity")
    return "Credentials are valid."


def _check_model(settings: Settings) -> str:
    if missing := settings.missing_for_stage(1):
        raise errors.config_missing(missing)
    _, api_call = _call(
        "bedrock-runtime",
        "converse",
        **build_converse_request(settings, "Say OK.", temperature=0, max_tokens=10),
    )
    return f"{settings.bedrock_model_id} answered in {api_call.latency_ms} ms."


def _check_knowledge_base(settings: Settings) -> str:
    if not settings.knowledge_base_id:
        raise errors.config_missing(["KNOWLEDGE_BASE_ID"])
    citations, _ = retrieve(settings, LEAVE_QUESTION)
    if not citations:
        raise errors.AppError(
            "kb_empty",
            503,
            "The Knowledge Base returned no results.",
            "Run the ingestion job and wait for it to complete.",
        )
    return f"Retrieved {len(citations)} chunks."


def _check_guardrail(settings: Settings) -> str:
    missing = [
        name
        for name in settings.missing_for_stage(4)
        if name != "KNOWLEDGE_BASE_ID"
    ]
    if missing:
        raise errors.config_missing(missing)
    _call(
        "bedrock-runtime",
        "converse",
        **build_converse_request(
            settings, "Say OK.", temperature=0, guarded=True, max_tokens=10
        ),
    )
    return f"Guardrail version {settings.guardrail_version} works with the model."


PREFLIGHT_CHECKS = [
    ("AWS credentials", _check_credentials),
    ("Model", _check_model),
    ("Knowledge Base", _check_knowledge_base),
    ("Guardrail", _check_guardrail),
]


def preflight() -> list[PreflightCheck]:
    settings = get_settings()
    results = []
    for name, check in PREFLIGHT_CHECKS:
        try:
            results.append(
                PreflightCheck(check=name, ok=True, message=check(settings))
            )
        except errors.AppError as exc:
            results.append(
                PreflightCheck(check=name, ok=False, message=exc.message, hint=exc.hint)
            )
    return results
