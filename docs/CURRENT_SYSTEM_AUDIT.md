# ResolveAI | Current system audit

**17 December 2026 · Phase 1 · 40/100.** The project demonstrates grounded lookups, tool calls and state changes on synthetic orders. The first milestone should be a full refund request that survives a restart, requires an independent decision and produces one verifiable mock ledger entry. Keep it local until identity and isolation tests pass.

[Measured baseline](BASELINE_EVALUATION.md) · [Feature matrix](FEATURE_MATRIX.md) · [TicketPilot comparison](TICKETPILOT_COMPARISON.md) · [Target design](TARGET_ARCHITECTURE.md) · [Roadmap](IMPLEMENTATION_ROADMAP.md) · [Test plan and cases](TESTING_STRATEGY.md)

## Scope and provenance

All 43 original files matched the Git blobs at [Pragatheswar-72/support-agent, 860a29f](https://github.com/Pragatheswar-72/support-agent/tree/860a29ff80f6e9b866e4cf1098c042e0da425f24) byte for byte. The project directory has no own Git metadata. Git discovers a parent repository with an unborn main branch and no tracked ResolveAI files. Matching content establishes a base revision, not local commit ancestry. Do not stage the parent directory. If history is needed later, use an independently authorized full checkout of the base revision and transfer the documentation after verifying the diff. No Git migration is part of this audit.

Retain [LICENSE](../LICENSE), MIT, copyright © 2026 Pragatheswar. The comparison credits the reference separately. No reference implementation was imported.

| Surface reviewed | Contents and role |
|---|---|
| Root and setup | Two entry points, README, license, requirements, example configuration names, Git/Docker exclusions and Dockerfile |
| Application | Six modules directly under `src` plus package initializer, four specialists and shared loop plus initializer, DB and seed plus initializer |
| Verification | Five test modules plus initializer, router harness and JSON, one GitHub workflow |
| Demo | Dev container, two manual Playwright scripts and six PNGs. Screenshots are documentation assets, excluded from behavioral evidence |

## What actually runs

```mermaid
flowchart TD
    UI["Streamlit app.py / browser session"] --> M["Caller adds history and last order"]
    API["FastAPI POST /chat / process dictionary"] --> M
    M --> R["LangGraph route node / one LLM classification"]
    R -->|ORDER| O[Order]
    R -->|REFUND| F[Refund]
    R -->|PAYMENT| P[Payment]
    R -->|FAQ| Q{FAQ cache hit?}
    R -->|ESCALATE| E["Warning log and generated ticket ID"]
    O & F & P --> L["Shared model and tool loop"]
    Q -->|no| L
    Q -->|yes| A["Return reply, usage and trace"]
    L --> T["Python tools"]
    T --> DB[(SQLite)]
    T --> KB[Keyword policies]
    T --> L
    L --> A
    E --> A
```

- [api.py](../api.py) exposes synchronous `GET /health` and `POST /chat` with Pydantic request, usage, trace and response types. A nonempty string can still be whitespace. Session IDs are caller-controlled or random hex. There is no ownership check, size ceiling, TTL, quota or per-session serialization. An unhandled orchestration error can become a 502 with exception text. A retry exhaustion normally returns 200 with an escalation.
- [app.py](../app.py) invokes the graph directly. It stores renderable messages, traces, tokens and a separate memory in Streamlit session state. It duplicates API turn handling and bypasses any future API-only controls. Both surfaces expose raw tool arguments and results. The sidebar counts usage across UI turns. API usage is per response.
- [memory.py](../src/memory.py) appends human/AI text pairs without trimming. Trace arguments take precedence over result IDs even on failed lookups. A failed lookup can displace a valid order. Context is prepended to the user text. A remembered order is a hint, never proof of ownership or consent.
- [orchestrator.py](../src/orchestrator.py) compiles one `StateGraph` at import without a checkpointer. The router sees augmented current text, while the specialist also receives history. Substring matching checks ORDER first, so an explanation containing multiple labels can override the intended one. Unknown output escalates. Each branch ends immediately. No task queue, handoff back to the supervisor, clarification state, groundedness check or completion test exists.
- [agents/base.py](../src/agents/base.py) binds a tool subset, calls once, then processes up to four batches. Within a batch every call runs sequentially. The signature compares whole batches with stringified arguments. Repetition within a batch, reordered dictionary keys or changing batches can defeat suppression. Unknown names or invalid arguments can raise. ToolMessage carries Python string representations. Empty text after a tool can expose the last result verbatim. Without a trace an empty answer can pass. Prompts asking for a tool do not enforce its use.
- [llm.py](../src/llm.py) loads dotenv and imports the Google adapter eagerly. It builds new clients for each router and specialist, prioritizing a Gemini key pool over a single key, optionally appending Groq. Groq alone can be configured if the dependencies exist. A process-wide mutable index sticks to the last success. Only quota substrings trigger rotation. No explicit application deadline, typed failure taxonomy, budget or circuit breaker. Token metadata is optional. Failed attempts are not fully counted.
- [errors.py](../src/errors.py) catches all ordinary exceptions, waits a fixed three seconds, retries the entire graph once, then calls the logging stub. A commit followed by a model timeout can be repeated. At the default cap, a router plus specialist may make six logical model invocations per attempt before provider rotation. A repeat can double that. This is a bound on loop invocations, not a latency or tool-call bound.

### Specialist and storage review

| Source | Actual capability | Consequential limit |
|---|---|---|
| [Order](../src/agents/order_agent.py) | Status, details and shipment mapping | Details expose a customer name. Tracking is a status template with no carrier feed, cancellation or investigation |
| [Refund](../src/agents/refund_agent.py) | Eligibility, initiation and order status | Order lookup wrapper duplicates the order agent. No explicit refund status tool despite router wording. Initiation only records requested |
| [Payment](../src/agents/payment_agent.py) | Payment lookup and status mutation | Accepts arbitrary method text. No confirmation, provider, transaction reconciliation or duplicate charge investigation |
| [FAQ](../src/agents/faq_agent.py) | Wraps one policy tool and caches the entire agent result by normalized augmented text | History, messages, reply and trace can remain in a process-global dictionary. No isolation, expiry or version. Identical prompts can reuse contextual replies across sessions. Router still runs |
| [Database](../src/backend/db.py) | SQLAlchemy 2 declarative Order, Payment and Refund. Configurable engine defaulting to a local SQLite file | Float money, free-text statuses, no currency, customer key, tenant, version, unique order linkage for payments/refunds or explicit FK enablement on SQLite. No migrations |
| [Seed](../src/backend/seed.py) | Merges ten fixed rows per table, including placeholder refunds, then commits | Repeating the command can undo demo activity. Empty-order detection misses partial seeds and races at startup |
| [Tools](../src/tools.py) | Import creates tables and checks order count. Each call opens a session. Primary key order reads and first matching payment/refund by order | Import affects test collection and evaluation. Mutable global engine override. Unindexed nonunique lookups become slower and ambiguous with growth. No workflow transaction |

**Critical write paths.** `initiate_refund` checks delivery and absence of an active refund in one session, then opens another to update or insert. A missing row uses count plus one as its ID, vulnerable to gaps and concurrent inserts. Rechecking sequentially is useful, but two simultaneous calls both reported success in the [controlled probe](BASELINE_EVALUATION.md). No amount, payment-state, policy-window or actor check occurs. The FAQ return conditions are separate prose. `process_payment` excludes paid and refunded states, so an unexpected failed state was accepted. Neither operation transfers money.

**Privacy and operational exposure.** [logging_config.py](../src/logging_config.py) formats JSON on the support logger. API middleware records method, path, status and elapsed time after a response. Uncaught failures can bypass that line. The decision log includes raw user text, and escalation logs context plus the last exception. There is no correlation ID, redaction, durable audit or authorization event. Prompt text, remembered context and model-selected IDs are untrusted. Restrict the current demo to synthetic data and local use.

### Delivery, tests and maintenance

- [requirements.txt](../requirements.txt) has 13 unbounded entries and combines UI, backend, provider and test dependencies. The legacy Google package has no direct imports. LangChain Core is imported through transitive installation. See the [version snapshot](BASELINE_EVALUATION.md). The example mentions provider keys but does not describe the database override. Keep secrets out of logs, images and test fixtures.
- [Dockerfile](../Dockerfile) builds the UI only, copies the context, and runs the merge seed before every start. No declared non-root user, health check, persistent store or API service. The Docker exclusions omit the Streamlit secrets file and common alternate virtual environment folders. Git ignores the secrets file independently. The [dev container](../.devcontainer/devcontainer.json) runs Streamlit with CORS and XSRF protections disabled. Keep those flags out of shared deployments.
- [CI](../.github/workflows/ci.yml) installs floating dependencies on Ubuntu Python 3.11 and runs pytest on main pushes and pull requests. No lock verification, migration gate, coverage threshold, container smoke, UI test, security checks or release stage. Screenshot scripts use hard-coded ports, browser timing and live requests, and overwrite images. Playwright is outside requirements.
- The [tests](../tests) distinguish SQLite tool checks from scripted responses. Missing coverage includes real provider contracts, storage conflicts, identity, concurrency, UI and restart behavior. [Evaluation](../eval/run_eval.py) calls the router only. It has no per-case fault isolation, task outcome or cost measurement. The [matrix](FEATURE_MATRIX.md) reconciles README claims.

## Engineering maturity

Each dimension has five independently scored two-point checks. **2** means working for the stated demo scope with source or test evidence, **1** means partial or fragile, **0** means absent or contradicted. Scores measure implementation maturity against the proposed platform. An absent capability costs two points and a partial one costs one. The table lists every check and deduction. This is engineering judgment, separate from test coverage.

| Dimension | Five checks with evidence | /10 |
|---|---|---:|
| Architecture | 2 shared graph, 2 reusable agent loop, 1 UI/API duplicate turn coordination, 1 tools mix persistence and policy, 0 no injected composition boundary (`api`, `app`, `tools`) | 6 |
| Agent intelligence | 2 five routes, 2 specialist tool sets, 1 substring classification, 0 no multi-step planning, 0 no outcome verification (`orchestrator`, `agents/base`) | 5 |
| Backend engineering | 2 typed HTTP contracts, 2 working synthetic CRUD paths, 1 partial message validation, 1 raw exception escape, 0 no versioned domain commands (`api`, `tools`) | 6 |
| Data persistence | 2 mapped entities, 2 persistent local writes, 0 no migrations, 0 no durable conversations, 0 no safe currency or balance invariants (`backend/db`, `memory`) | 4 |
| Reliability | 1 broad retry, 1 batch repetition guard, 1 quota-only failover, 0 no idempotent transaction, 0 no crash recovery (`errors`, `llm`, `tools`) | 3 |
| Security | 1 specialist tool subsets lack actor permissions, 0 no authentication, 0 no owner/tenant enforcement, 0 no log minimization, 0 no abuse controls (`api`, `agents`, `orchestrator`) | 1 |
| Evaluation | 2 passing offline suite, 2 labeled route harness, 1 narrow scenario diversity, 0 no outcome scoring, 0 no comparative regression gate (`tests`, `eval`) | 5 |
| Observability | 2 structured logger, 1 response-only timing, 1 partial token count, 0 no linked spans, 0 no durable action audit (`logging_config`, `api`, `llm`) | 4 |
| Scalability | 1 cache without bounds, 1 reusable engine with weak lookup indexing, 0 process-local state, 0 no backpressure, 0 no load evidence (`faq_agent`, `db`, `api`) | 2 |
| Deployment readiness | 2 UI container definition, 2 automated unit CI, 0 no reproducible lock, 0 no full-stack readiness, 0 no migration/restore or release plan in base (Dockerfile, CI) | 4 |
| **Total** | Equal weights. A passing suite cannot compensate for unauthorized writes. | **40** |

**Decision order.** First establish explicit initialization, owner-scoped transactions and repeatable tests. Then persist the conversation, implement the human decision with crash recovery, and enforce real identities before shared access. Provider tuning and UI expansion follow the refund proof.
