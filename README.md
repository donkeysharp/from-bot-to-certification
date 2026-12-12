# From Bot to Certification

A live demo for a talk on the AWS Certified AI Practitioner exam (AIF-C01). An HR chatbot for the fictional Acme Corp evolves through four stages:

1. Raw foundation model
2. Prompt engineering
3. Grounded with RAG (Bedrock Knowledge Bases)
4. Responsible AI and security (Bedrock Guardrails)

All answers come from live Amazon Bedrock calls. The design is in [SPEC.md](SPEC.md).

## Run it

You need [uv](https://docs.astral.sh/uv/) and the AWS resources from [AWS_SETUP.md](AWS_SETUP.md).

```
cp .env.example .env
uv sync
uv run uvicorn app.main:app --port 8000
```

Open http://127.0.0.1:8000 and click **Preflight**. It makes a few small paid calls to check credentials, the model, the Knowledge Base and the guardrail.

The app reads `.env` at startup, so restart it after a change. Variables already exported in your shell win over `.env`, including `AWS_PROFILE`.

## Presenting

- Keys `1` to `4` switch stage when no text field is focused.
- **Compare** sends one question to two stages side by side.
- **Run 3x** (Stage 1) sends the same prompt three times to show nondeterminism.
- Each answer has an **Under the Hood** panel with APIs, latency, tokens and guardrail results.

Use fake personal data only. In Stage 4 the question reaches the Knowledge Base search before the guardrail checks it.

## Tests

The tests replace the AWS clients, so they need no credentials.

```
uv run pytest
```
