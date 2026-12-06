# HR Policy AI Assistant | Secure Agentic RAG on Google Cloud

An end-to-end, cloud-deployed HR policy assistant that answers employee questions using retrieval-augmented generation (RAG). The system combines hybrid retrieval, semantic re-ranking, conversational memory, security guardrails, semantic caching, model fallback and LLM-based evaluation to deliver grounded answers with source citations.

**Stack:** Python · LangChain · LangGraph · Streamlit · Qdrant · Jina AI · Vertex AI Gemini · Groq · LiteLLM · LangSmith · Google Cloud · Docker

## Key features

- **Agentic RAG:** LangChain agent with a guarded HR policy search tool and LangGraph conversational memory.
- **Hybrid retrieval:** Dense vector similarity and BM25 sparse retrieval in Qdrant, followed by Jina re-ranking.
- **Document ingestion:** Separate raw and processed zones in Google Cloud Storage; supports TXT, PDF, DOCX and PPTX.
- **Security:** Google Cloud Model Armor input/output guardrails, HR scope filtering, employee access controls and IAM-based service permissions.
- **Semantic cache:** Reuses relevant previous answers to reduce redundant retrieval and model calls; cached responses still pass through output safety checks.
- **Model resilience:** LiteLLM routes requests to Vertex AI Gemini as the primary model, with Groq as a fallback.
- **Observability and evaluation:** LangSmith tracing, correctness and groundedness evaluation, and latency measurement.
- **Deployment:** Docker container images stored in Artifact Registry and deployed to Cloud Run.

## System architecture

![System architecture](docs/images/architecture.webp)

The application is organized into three layers: employee access, the Cloud Run application runtime, and external cloud services. At runtime, the Streamlit application validates the input, checks the semantic cache, invokes the guarded agent when necessary, and validates the output before returning an answer.

## Data ingestion pipeline

![Data ingestion pipeline](docs/images/ingestion.webp)

1. Upload source documents from `data/` into the GCS raw zone.
2. Parse documents and store processed JSON containing text and policy-category metadata in the processed zone.
3. Split text into 500-character chunks with 60-character overlap.
4. Generate 768-dimensional dense embeddings using `jina-embeddings-v2-base-en` and prepare BM25 sparse representations.
5. Upsert the chunks and vectors into Qdrant Cloud for hybrid retrieval.

The ingestion pipeline is separate from the query runtime and is designed to be idempotent. `hr_assistant/ingestion.py` is the only writer to Qdrant.

| Qdrant collection | Purpose |
| --- | --- |
| `hr_policies` | Clean HR policy corpus |
| `hr_policies_noisy_demo` | HR and non-HR documents mixed together to demonstrate retrieval under noisy conditions |

## Query and retrieval flow

```mermaid
flowchart TD
    A[Streamlit chat UI] --> B[Input safety guardrail]
    B --> C{Semantic cache hit?}
    C -->|Yes| H[Output safety guardrail]
    C -->|No| D[Guarded agent]
    D --> E[HR policy search tool]
    E --> F[Qdrant hybrid retrieval]
    F --> G[Jina reranker]
    G --> I[Grounded answer via LiteLLM]
    I --> H
    H --> J[Answer with citations]
```

The search tool retrieves a broad candidate set (`RERANK_CANDIDATE_K`), re-ranks it, and returns the most relevant chunks (`TOP_K_RESULTS`). The model uses these chunks to generate a grounded answer. Conversation memory supports follow-up questions within a thread; in-memory state is not durable across container restarts or independent instances.

## Security and reliability

| Component | Responsibility |
| --- | --- |
| Input guardrail | Screens incoming prompts for unsafe content and prompt injection according to the configured Model Armor template. |
| Guarded search tool | Restricts retrieval to the intended HR policy scope. |
| Output guardrail | Screens generated and cached answers before delivery. |
| Semantic cache | Avoids unnecessary model calls for equivalent queries. |
| LiteLLM Router | Provides primary/fallback model routing. |
| IAM | Controls access to Google Cloud resources through service identities and least-privilege permissions. |
| Secret Manager | Stores sensitive configuration outside source code. |

The implemented AI safety service is **Google Cloud Model Armor**, not Google Cloud Armor. Cloud Armor is a separate web application firewall and DDoS protection service; its deployment is not shown in this architecture. Guardrails reduce risk but do not guarantee prevention of all unsafe outputs or data leakage. External model, embedding and tracing providers must be approved for the data they receive.

## Google Cloud services

| Service | Role in the project |
| --- | --- |
| Cloud Storage (GCS) | Raw policy documents and processed JSON artifacts |
| Vertex AI | Primary Gemini model inference |
| Model Armor | Input and output AI safety screening |
| Artifact Registry | Docker image repository |
| Cloud Run | Managed container hosting for the Streamlit application |
| IAM | Runtime and deployment permissions |
| Secret Manager | Secure application configuration |

## RAG evaluation and observability

The evaluation pipeline runs the HR assistant against reference question-answer pairs and uses an independent LLM judge (Groq `openai/gpt-oss-120b`) to assess answer quality. Results are recorded in LangSmith Datasets & Experiments.

| Metric | Meaning | Observed result |
| --- | --- | --- |
| Correctness | Agreement with the reference answer | 1.00 (9/9) |
| Groundedness | Support for the answer in retrieved policy context | 1.00 (9/9) |
| Latency | End-to-end experiment response time | 9.88 s (P50) |

![LangSmith RAG evaluation results](docs/images/rag-evaluation.webp)

The screenshot shows nine evaluated examples with perfect binary judge scores in that experiment. These results are limited to the displayed dataset and do not establish universal accuracy or production performance. Broader evaluation should include ambiguous questions, out-of-scope requests, noisy retrieval, guardrail behavior and fallback scenarios.

LangSmith tracing supports inspection of agent execution, retrieval/tool calls and model responses where instrumentation is enabled. LangGraph Studio can also be used to inspect the agent graph.

## Run locally

### Prerequisites

- Python, pip and Google Cloud CLI
- A configured Google Cloud project and GCS bucket
- Qdrant Cloud and Jina AI credentials
- Vertex AI and Model Armor access; Groq credentials for fallback
- LangSmith credentials for tracing and evaluation

### 1. Install dependencies

```bash
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1
# Linux/macOS: source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure the environment

Copy `.env.example` to `.env` and populate the project configuration. The base README identifies the following variables:

```dotenv
PROJECT_ID=
LOCATION=
GCS_BUCKET_NAME=
JINA_API_KEY=
QDRANT_URL=
QDRANT_API_KEY=
LANGSMITH_API_KEY=
LANGSMITH_TRACING=true
```

Also configure the fallback model and Model Armor settings using the deployment branch's configuration and environment template. Do not commit credentials or `.env` files.

For local Google Cloud application credentials, run:

```bash
gcloud auth application-default login
```

### 3. Ingest documents (one-time setup)

```bash
python ingest.py
```

Skip this step if the required Qdrant collections are already populated.

### 4. Start Streamlit

```bash
streamlit run app.py
```

Open `http://localhost:8501` in your browser and ask an HR policy question.

## Deploy to Google Cloud Run

The deployment flow is **Dockerfile → Docker image → Artifact Registry → Cloud Run**. The commands below are illustrative Bash commands; replace the placeholder project, region, repository and service-account values with your own. Configure the required APIs, IAM permissions, runtime environment variables and Secret Manager references before serving traffic.

```bash
PROJECT_ID=your-project-id
REGION=us-central1
REPOSITORY=hr-assistant
SERVICE=hr-rag-assistant
IMAGE="$REGION-docker.pkg.dev/$PROJECT_ID/$REPOSITORY/$SERVICE:v1"
RUNTIME_SA="your-runtime-sa@$PROJECT_ID.iam.gserviceaccount.com"
```

### 1. Create the Artifact Registry repository (once)

```bash
gcloud config set project "$PROJECT_ID"
gcloud artifacts repositories create "$REPOSITORY" \
  --repository-format=docker --location="$REGION"
gcloud auth configure-docker "$REGION-docker.pkg.dev"
```

### 2. Build the Docker image

From the directory containing the project's Dockerfile:

```bash
docker build --platform linux/amd64 -t "$IMAGE" .
```

The container must start Streamlit on `0.0.0.0` and listen on the configured Cloud Run port (8080 in this example).

### 3. Push the image to Artifact Registry

```bash
docker push "$IMAGE"
```

### 4. Deploy the image to Cloud Run

```bash
gcloud run deploy "$SERVICE" \
  --image "$IMAGE" \
  --region "$REGION" \
  --port 8080 \
  --service-account "$RUNTIME_SA" \
  --no-allow-unauthenticated
```

This example keeps the Cloud Run service private by default. Configure authorized access and the application's runtime settings before opening the service URL. Grant the runtime service account only the permissions required for Vertex AI, Model Armor, GCS (if used at runtime) and the relevant secrets. Keep ingestion permissions separate where possible. Cloud services and external APIs may incur charges.

## Useful commands

| Command | Purpose |
| --- | --- |
| `python ingest.py` | Build both vector collections |
| `python ingest.py --force` | Rebuild ingestion |
| `python ingest.py --hr-only` | Ingest clean HR corpus only |
| `python ingest.py --noisy-only` | Ingest noisy demonstration corpus only |
| `python main.py` | CLI demonstration |
| `streamlit run app.py` | Launch chat UI |
| `python -m hr_assistant.tracing` | Check tracing configuration |
| `langgraph dev` | Launch LangGraph Studio |

## Repository organization

The original project is organized into numbered modules covering configuration, prompts, logging, document loading, processing, splitting, embeddings, vector storage, ingestion, re-ranking, tools, LLM configuration, agent orchestration, pipeline execution and tracing under `hr_assistant/`. Entry points include `ingest.py`, `main.py`, `app.py` and `studio_graph.py`.

| Branch | Scope |
| --- | --- |
| `basic-rag` | Core ingestion, retrieval and agent pipeline |
| `security` | Guardrails, scope filtering, semantic cache, evaluation, red-team testing and fallback |
| `deployment` | Containerized cloud deployment and employee access |

See `docs/` for module-level documentation and `commands.md` for provisioning commands where available. This README describes the combined deployment-stage architecture rather than the basic branch alone.
