### Workflow Rule (Spec First)
1. **First**, write a detailed `SPEC.md` covering architecture, API contracts, UI layout, AWS Bedrock integration details, and the file tree.
2. **Stop and ask for my approval** on `SPEC.md` before creating any application code.
3. Once approved, initialize the project with `uv`, implement the app, and generate an `AWS_SETUP.md` guide with exact steps to configure the required AWS Bedrock resources.

---

### Core Concept: The Interactive Evolution Timeline
The app is an **Internal Company HR Policy Chatbot** that evolves live on screen across **4 selectable stages** via a top interactive timeline bar. Clicking any stage updates:
1. The **live backend behavior** (which AWS Bedrock capabilities are active).
2. A **side panel ("Exam Lens")** showing the mapped **AWS AIF-C01 Domain**, its **exam weight (%)**, the **AWS services active in this stage**, and **key exam concepts** being demonstrated.
3. **One-click Demo Prompts** tailored to that stage so I can trigger specific behaviors live during the talk without typing.

#### The 4 Stages to Build
- **Stage 1: Raw Foundation Model**
  - **Mapped Exam Domains:** Domain 1 (Fundamentals of AI/ML — 20%) & Domain 2 (Fundamentals of GenAI — 24%)
  - **Backend Behavior:** Calls Amazon Bedrock `bedrock-runtime` **`converse` API** directly using **Meta Llama 4 Maverick 17B** (default: `us.meta.llama4-maverick-17b-instruct-v1:0` via `.env`, easily swappable to another Meta Llama or Qwen3 model ID). Exposes a live **Temperature** slider (`0.0` to `1.0`) to demonstrate nondeterminism.
  - **Demo Goal:** Ask about company-specific HR policies (e.g., *"How many days of parental leave does Acme Corp offer?"*) to demonstrate **knowledge cutoffs and hallucinations**.
- **Stage 2: Prompt Engineering**
  - **Mapped Exam Domain:** Domain 3 (Applications of Foundation Models — 28%)
  - **Backend Behavior:** Calls `converse` API with an editable **System Prompt** (role, tone, constraints, and instructions to admit when it doesn't know).
  - **Demo Goal:** Show how system prompts curb hallucinations and shape output, while still proving prompting alone cannot inject large, changing private documents.
- **Stage 3: Grounded with RAG (Knowledge Base)**
  - **Mapped Exam Domain:** Domain 3 (Applications of Foundation Models — 28%)
  - **Backend Behavior:** Calls Amazon Bedrock `bedrock-agent-runtime` **`retrieve` API** against a live **Amazon Bedrock Knowledge Base** (`KNOWLEDGE_BASE_ID` in `.env`), injects the retrieved chunks into the prompt context, and generates the response via **`converse`** (ensuring full compatibility with Meta Llama and Qwen models).
  - **Demo Goal:** Ask the exact same HR policy question from Stage 1. Display the grounded answer **alongside expandable source citations** (S3 document URI, relevance score, and retrieved text chunks).
- **Stage 4: Responsible AI, Guardrails & Security**
  - **Mapped Exam Domains:** Domain 4 (Guidelines for Responsible AI — 14%) & Domain 5 (Security, Compliance, and Governance — 14%)
  - **Backend Behavior:** Runs the Stage 3 RAG pipeline (`retrieve` + `converse`) with a live **Amazon Bedrock Guardrail** attached via `guardrailConfig` (`GUARDRAIL_ID` and `GUARDRAIL_VERSION` in `.env`, with `trace="enabled"`).
  - **Demo Goal:** Run one-click adversarial prompts (e.g., **prompt injection**, **asking for the CEO's salary / denied topic**, or **sending a fake SSN / PII**) and visually highlight when the Guardrail intervenes or redacts content.

---

### Tech Stack & Constraints
- **Python & Packaging:** Python 3.12+ managed strictly with **`uv`** (`pyproject.toml`, `uv run uvicorn ...`).
- **Backend:** **FastAPI** + `pydantic-settings` (for `.env` config) + `boto3` (live AWS Bedrock calls only—no mock mode).
- **Frontend:** Lightweight, zero-build-step frontend served directly by FastAPI (Jinja2 or static HTML + Tailwind CSS via CDN + vanilla JS or HTMX). Must look clean, modern, and readable on a projector (large fonts, high contrast, dark/light toggle optional).
- **Live Telemetry / Inspector Panel:** Under every assistant response, show a collapsible **"Under the Hood"** badge with:
  - Active AWS APIs called (`converse` vs. `retrieve` + `converse`)
  - Model ID & Latency (ms)
  - Token usage (`inputTokens`, `outputTokens`, `totalTokens`)
  - Retrieved chunks & relevance scores (Stage 3+)
  - Guardrail status & intervention trace (Stage 4)
- **Error Handling:** If an AWS credential, Knowledge Base ID, or Guardrail ID is missing or misconfigured, surface a clear, presenter-friendly banner in the UI instead of crashing with a 500 error.

---

### Deliverables
1. `SPEC.md` (created first for my review)
2. Full FastAPI + lightweight frontend app managed with `uv`
3. `.env.example` with all required AWS variables (`AWS_REGION=us-east-1`, `BEDROCK_MODEL_ID=us.meta.llama4-maverick-17b-instruct-v1:0`, `KNOWLEDGE_BASE_ID`, `GUARDRAIL_ID`, `GUARDRAIL_VERSION`)
4. `sample_docs/acme_hr_policy.md` — a fun, realistic 1-page fictional HR policy document I can upload to S3 to populate my Bedrock Knowledge Base before the talk
5. `AWS_SETUP.md` — concise step-by-step instructions for creating the S3 bucket, Bedrock Knowledge Base, Bedrock Guardrail (with a denied topic + PII filter + prompt attack filter), and least-privilege IAM policy.
