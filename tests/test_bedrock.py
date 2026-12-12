import pytest
from botocore.exceptions import (
    ClientError,
    EndpointConnectionError,
    NoCredentialsError,
    ReadTimeoutError,
)

from app import bedrock, errors
from app.config import Settings
from app.schemas import ChatRequest

SSN = "123-45-6789"


class FakeClient:
    """Records calls and returns canned responses."""

    def __init__(self, converse_response=None, chunks=None):
        self.calls = []
        self.converse_response = converse_response or answer("Hello")
        self.chunks = chunks if chunks is not None else [chunk("17 weeks")]

    def converse(self, **kwargs):
        self.calls.append(("converse", kwargs))
        return self.converse_response

    def retrieve(self, **kwargs):
        self.calls.append(("retrieve", kwargs))
        return {"retrievalResults": self.chunks}


def chunk(text):
    return {
        "content": {"text": text},
        "location": {"s3Location": {"uri": "s3://bucket/policy.md"}},
        "score": 0.7,
    }


def answer(text, stop_reason="end_turn", trace=None):
    response = {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
        "stopReason": stop_reason,
        "usage": {"inputTokens": 10, "outputTokens": 5, "totalTokens": 15},
    }
    if trace:
        response["trace"] = {"guardrail": trace}
    return response


@pytest.fixture
def use_client(monkeypatch):
    settings = Settings(
        _env_file=None,
        aws_region="us-east-1",
        bedrock_model_id="model",
        knowledge_base_id="KB12345678",
        guardrail_id="gr123",
        guardrail_version="1",
    )
    monkeypatch.setattr(bedrock, "get_settings", lambda: settings)

    def install(client):
        monkeypatch.setattr(bedrock, "get_client", lambda service: client)
        return client

    return install


def ask(stage, message="Question?", **kwargs):
    return bedrock.chat(ChatRequest(stage=stage, message=message, **kwargs))


def test_stage_1_sends_only_the_question(use_client):
    client = use_client(FakeClient())
    result = ask(1, system_prompt="ignored")

    [(name, request)] = client.calls
    assert name == "converse"
    assert "system" not in request
    assert "guardrailConfig" not in request
    assert request["messages"][0]["content"] == [{"text": "Question?"}]
    assert result.guardrail is None
    assert result.telemetry.usage.total_tokens == 15


def test_stage_2_system_prompt(use_client):
    client = use_client(FakeClient())
    ask(2)
    ask(2, system_prompt="Custom")
    ask(2, system_prompt="")

    requests = [request for _, request in client.calls]
    assert requests[0]["system"] == [{"text": bedrock.DEFAULT_SYSTEM_PROMPT}]
    assert requests[1]["system"] == [{"text": "Custom"}]
    assert "system" not in requests[2]


def test_stage_3_adds_retrieved_context(use_client):
    client = use_client(FakeClient())
    result = ask(3)

    assert [name for name, _ in client.calls] == ["retrieve", "converse"]
    content = client.calls[1][1]["messages"][0]["content"]
    assert "17 weeks" in content[0]["text"]
    assert content[1] == {"text": "Question?"}
    assert result.citations[0].uri == "s3://bucket/policy.md"
    assert [call.name for call in result.telemetry.api_calls] == [
        "retrieve",
        "converse",
    ]


def test_stage_3_still_answers_without_results(use_client):
    client = use_client(FakeClient(chunks=[]))
    assert ask(3).citations == []
    context = client.calls[1][1]["messages"][0]["content"][0]["text"]
    assert "No relevant documents" in context


def test_stage_4_guards_only_the_question(use_client):
    client = use_client(FakeClient())
    result = ask(4)

    request = client.calls[1][1]
    assert request["messages"][0]["content"][1] == {
        "guardContent": {"text": {"text": "Question?"}}
    }
    assert request["guardrailConfig"] == {
        "guardrailIdentifier": "gr123",
        "guardrailVersion": "1",
        "trace": "enabled",
    }
    assert result.guardrail.status == "none"


def test_stage_4_blocked_topic_hides_citation_text(use_client):
    trace = {
        "inputAssessment": {
            "gr123": {
                "topicPolicy": {
                    "topics": [
                        {
                            "name": "Executive Compensation",
                            "type": "DENY",
                            "action": "BLOCKED",
                        }
                    ]
                }
            }
        }
    }
    use_client(
        FakeClient(
            answer("Sorry, blocked.", "guardrail_intervened", trace),
            chunks=[chunk("The CEO earns a lot")],
        )
    )
    result = ask(4)

    assert result.guardrail.status == "blocked"
    assert result.guardrail.findings[0].name == "Executive Compensation"
    assert result.citations[0].text is None
    assert "earns a lot" not in result.model_dump_json()


def test_stage_4_masks_pii_everywhere(use_client):
    trace = {
        "modelOutput": [f"raw output {SSN}"],
        "inputAssessment": {
            "gr123": {
                "sensitiveInformationPolicy": {
                    "piiEntities": [
                        {
                            "match": SSN,
                            "type": "US_SOCIAL_SECURITY_NUMBER",
                            "action": "ANONYMIZED",
                        }
                    ]
                }
            }
        },
    }
    use_client(FakeClient(answer("You get 23 days.", trace=trace)))
    result = ask(4, message=f"My SSN is {SSN}.")

    assert result.guardrail.status == "masked"
    assert result.displayed_question == "My SSN is {US_SOCIAL_SECURITY_NUMBER}."
    assert result.citations[0].text == "17 weeks"
    assert SSN not in result.model_dump_json()


def test_output_assessment_can_block(use_client):
    trace = {
        "outputAssessments": {
            "gr123": [
                {
                    "contentPolicy": {
                        "filters": [{"type": "INSULTS", "action": "BLOCKED"}]
                    }
                }
            ]
        }
    }
    use_client(FakeClient(answer("Blocked.", "guardrail_intervened", trace)))
    result = ask(4)
    assert result.guardrail.status == "blocked"
    assert result.guardrail.findings[0].source == "output"


def test_unknown_intervention_counts_as_blocked(use_client):
    use_client(FakeClient(answer("Blocked.", "guardrail_intervened")))
    assert ask(4).guardrail.status == "blocked"


def test_reasoning_blocks_are_not_shown():
    response = {
        "output": {
            "message": {
                "content": [
                    {"reasoningContent": {"reasoningText": {"text": "hmm"}}},
                    {"text": "Answer"},
                ]
            }
        }
    }
    assert bedrock.extract_answer(response) == "Answer"


def client_error(code, message=""):
    return ClientError({"Error": {"Code": code, "Message": message}}, "Operation")


@pytest.mark.parametrize(
    ("exc", "operation", "code"),
    [
        (NoCredentialsError(), "converse", "credentials"),
        (client_error("ExpiredTokenException"), "converse", "credentials"),
        (client_error("AccessDeniedException"), "converse", "access_denied"),
        (client_error("ThrottlingException"), "converse", "throttled"),
        (client_error("ResourceNotFoundException"), "retrieve", "kb_not_found"),
        (
            client_error("ValidationException", "The guardrail identifier is invalid"),
            "converse",
            "guardrail_not_found",
        ),
        (
            client_error(
                "ValidationException", "The provided model identifier is invalid"
            ),
            "converse",
            "model_unavailable",
        ),
        (ReadTimeoutError(endpoint_url="x"), "converse", "timeout"),
        (EndpointConnectionError(endpoint_url="x"), "converse", "timeout"),
        (client_error("InternalServerException"), "converse", "aws_error"),
    ],
)
def test_aws_errors_are_mapped(exc, operation, code):
    assert errors.from_aws(exc, operation).code == code
