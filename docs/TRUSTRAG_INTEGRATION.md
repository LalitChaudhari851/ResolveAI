# TrustRAG compatibility and operating boundary

Source review used [TrustRAG revision 20c16e2](https://github.com/LalitChaudhari851/TrustRAG/tree/20c16e29abf8fea10da6550cbd482d0c6589d71c). No local service or checkout was positively identified. No service call, indexing, upload or inference was performed against TrustRAG. HTTPX contract doubles verify the ResolveAI adapter. Live compatibility remains unverified. All links below pin the reviewed upstream revision.

| Capability | TrustRAG implementation | ResolveAI requirement | Integration method | Compatibility status |
|---|---|---|---|---|
| Synchronous API | [FastAPI](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/app/main.py) POST /query, [ChatStreamRequest](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/app/models/api_schemas.py) with trimmed q (1–8000), optional thread_id, retrieval_mode, candidate_limit (1–100), reranker thresholds, return_trace | Stateless evidence | Send canonical q, bounded candidate_limit and return_trace false. No thread or customer text | Contract tested |
| Evidence | [Pipeline](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/app/agents/pipeline.py) generated outcome, sources strings with source and section, excerpt up to 4000 characters, answer, optional trace | Exact support and version | Ignore generated prose and traces. Require exact approved filename, section and policy line. Only render that line | Conditional on ingestion preserving all three |
| Refusal | Pipeline may return policy_refusal, insufficient_evidence or conversation | No invented answer | Denied, missing or invalid response respectively. Missing required fields also fail closed | Contract tested |
| Streaming | [POST /v1/chat/stream](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/app/api/routes/chat.py), source cards with short snippets, token, done and error events, thread persistence | No remote conversation state | Skip streaming and thread/feedback APIs | Unused |
| Identity | [Auth](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/app/api/auth.py) anonymous cookie or X-API-Key mapped to principal by digest | Separate service identity | Dedicated local service key in backend environment only | Contract tested |
| Access | [Document policy](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/app/api/document_access.py) restricted exact source grants, Qdrant filter plus evidence checks | Tenant and role binding | No shared tenant semantics. Restrict both ends to global public synthetic files. Recheck live membership and allowlist locally | Private integration blocked |
| Retrieval | [Embeddings](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/app/services/retrieval/embedding.py) local SentenceTransformers all-mpnet-base-v2 or optional Gemini and FastEmbed BM25. [Qdrant](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/app/services/retrieval/qdrant_service.py) named dense and sparse, native RRF, remote, embedded data/local_qdrant or memory | Local service isolation | Keep all models, index and fusion upstream. No vector client here | Live run blocked |
| Ranking | [Ranking](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/app/services/retrieval/ranking_service.py) FlashRank TinyBERT and score or margin cutoffs. Pipeline modes include tinybert, rrf and fusion | Keep available evidence quality | Respect upstream filtering. No invented scores, page numbers or upstream IDs. ResolveAI IDs come from the pinned manifest | Partial |
| Ingestion | [Processor](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/app/ingestion/processor.py) file processing with relative source, revision, chunks, section and manifest | Preserve version and section | Use a disposable collection of current public Markdown only. Test filename and heading preservation independently | Unverified |
| Evaluation | [Retrieval metrics](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/evals/retrieval_metrics.py) recall, precision, MRR, nDCG, coverage and bootstrap | Independent provisional set | [Local evaluation](KNOWLEDGE_EVALUATION.md) with explicit denominators | Separate evaluation |
| Readiness | [GET /ready](https://github.com/LalitChaudhari851/TrustRAG/blob/20c16e29abf8fea10da6550cbd482d0c6589d71c/app/main.py) checks Qdrant, dimensions and thread DB. Also /config and /graph | Minimal health | Require HTTP 200 with `{"status":"ready"}`. Never import remote configuration | Contract tested |
| Local dependencies | API startup and generated pipeline may contact providers such as Groq or enable telemetry | No hosted services | Loopback alone cannot guarantee upstream isolation. No dedicated HTTP retrieval-only operation identified | Separate offline verification required |
| License | No root license or declared repository license identified at reviewed revision | Preserve attribution and rights | Link to source, reuse the HTTP interface only. No upstream code or assets vendored. Confirm permissions before any redistribution | Source reuse excluded |

## Data flow

```mermaid
sequenceDiagram
    participant G as Specialist
    participant R as ResolveAI retrieval
    participant D as Identity store
    participant T as Local TrustRAG
    G->>R: Validated topic and actor
    R->>D: Check live session and membership
    R->>R: Intersect current tenant scope with public manifest
    alt Approved common public topic
        R->>T: POST /query with service key and canonical titles
        T-->>R: Outcome and sources
        R->>D: Recheck session
        R->>R: Match filename, section, policy line and complete topic set
        R-->>G: Verified statements and citations or abstention
    else Restricted or unresolved
        R-->>G: No content
    end
```

The synthetic provider resolves applicable current versions first. A tenant override shadows the global topic. It cannot fall through to a common policy when the override is private. Public text still requires a signed-in user. The staff and manager documents are available to the typed retrieval service with appropriate live actors. The customer MCP surface never grants those roles. The historical FAQ path remains the default for existing demonstrations.

## Connecting an already isolated instance

Use only an operator-verified, network-isolated test instance with preinstalled local models and no hosted inference, vector storage or telemetry. Upstream needs AUTH_MODE=apikey, DOCUMENT_ACCESS_MODE=restricted and DOCUMENT_POLICY_FILE mapping the dedicated service principal to exact allowed filenames. Use a fresh synthetic collection. Never reuse personal indexes. Review the list below before any manual ingestion. No ingestion is performed by ResolveAI.

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
(Get-Content knowledge/catalog.json -Raw | ConvertFrom-Json).PSObject.Properties |
    Where-Object { $_.Value.current -and $_.Value.tenant -eq 0 -and $_.Value.access -eq 'public' } |
    Select-Object -ExpandProperty Name
```

In the API terminal from [local setup](LOCAL_DEVELOPMENT_SETUP.md), before Uvicorn, substitute the actual loopback port of the dedicated test instance. Do not run this against the default upstream setup without verifying offline operation. Enter the service key privately.

```powershell
$env:RESOLVE_KNOWLEDGE_PROVIDER = 'trustrag'
$env:TRUSTRAG_ISOLATED_LOCAL = '1'
$env:TRUSTRAG_BASE_URL = 'http://127.0.0.1:8112'
$env:TRUSTRAG_TOP_K = '5'
$env:TRUSTRAG_TIMEOUT_SECONDS = '4'
$env:TRUSTRAG_RETRIES = '1'
$env:TRUSTRAG_API_KEY = [System.Net.NetworkCredential]::new('',(Read-Host 'Dedicated local service key' -AsSecureString)).Password
& $py -c "from src.knowledge.trustrag import TrustRAG; t=TrustRAG.configured(); print(t.check_health()); t.close()"
& $py -m uvicorn api:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
Remove-Item Env:TRUSTRAG_API_KEY
```

The opt-in variable is operator attestation. ResolveAI cannot audit upstream egress. HTTPX disables proxy inheritance and redirects. The adapter requires literal loopback HTTP, a service key, a timeout above zero and at most 30 seconds per network operation, up to two connection retries and a limit of 1–10. The service caps a query response at 512000 decoded bytes. No read timeout retry or fallback to unrelated content. Restart the API after changing provider settings. Verify the signed-in return-policy demo and confirm the trace reports trustrag and a current citation. A readiness response alone cannot establish retrieval compatibility.
