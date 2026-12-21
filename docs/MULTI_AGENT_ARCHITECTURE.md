# Support graph | Phase 3

> Phase 5 supersedes the historical identity and setup details below. Use [authenticated setup](LOCAL_DEVELOPMENT_SETUP.md), [current grant checks and cumulative policy](SECURITY_ARCHITECTURE.md) and [identity schema 0004](AUTHENTICATION.md).

> Historical design. Phase 4 adds revision 0003 and human review. The former direct mock settlement endpoint now submits a proposal. See [current policy](HUMAN_IN_THE_LOOP.md), [API](APPROVAL_API.md) and [approval recovery](APPROVAL_RECOVERY.md) for current behavior.

[Run locally](LOCAL_DEVELOPMENT_SETUP.md) · [Memory](CONVERSATION_MEMORY.md) · [Recovery](WORKFLOW_RECOVERY.md) · [Evaluation](AGENT_EVALUATION.md)

FastAPI and Streamlit enter `src.workflows.runtime.turn`. A server-selected Identity, a scoped engine and one stored workflow follow the request through the graph. The compatibility hook in `src/orchestrator.py` uses a context variable local to the invocation. Direct calls to the old low-level router outside that context still use the original provider code, process memory helpers and simulated escalation. Use `turn` for new integrations.

## Orchestration

```mermaid
flowchart TD
    U[Chat or UI] --> B[Claim conversation and persist input]
    B --> S[Supervisor]
    S --> R{Deterministic plan?}
    R -->|no| P[Optional read-only provider]
    R -->|yes| V[Validate plan]
    P --> V
    V --> D[Dispatch ready tasks]
    D -->|clarify or exhausted| A[Review coverage and evidence]
    D --> W[Named worker nodes]
    W --> J[Join by task index]
    J -->|pending| D
    J -->|done| A
    A -->|unresolved issue| T[Open or reuse ticket]
    T --> F[Finalize response and events]
    A -->|answer or question| F
    F --> C[Commit history and workflow result]
```

`types.State` carries identifiers, input, history, plan, pending indices, results, budgets, usage and response fields. Pydantic rejects unexpected keys, unknown tool names, invalid argument scopes, forward or cyclic dependencies, duplicate operations on the same target and multiple financial commands. A plan holds at most twelve tasks. A model can suggest up to eight reads or escalation. An order it names must appear in the current message. A fixed map selects the agent. Parallel results merge by task index, reject conflicting writes and render in plan order. Other fields have a single writer per step.

## Independent reads and dependencies

```mermaid
sequenceDiagram
    participant S as Supervisor
    participant O as Order
    participant K as FAQ
    participant R as Refund
    participant V as Review
    S->>S: Resolve unique owned product
    par First wave
        S->>O: Details for 1001
        O-->>S: Items and order reference
    and
        S->>K: Return policy
        K-->>S: Text and FAQ source
    end
    S->>R: Eligibility after details
    R-->>S: Available balance or refusal
    S->>V: Check results against task list
    V-->>S: One evidence-derived reply
```

LangGraph `Send` releases ready reads together with at most five concurrent workers. A mutation runs alone. For cancellation plus refund, cancellation eligibility and payment lookup precede refund eligibility. A ticket requests review. No cancellation is executed. A failed prerequisite blocks dependent tasks. A missing reference pauses the plan and asks for clarification.

| Role | Capabilities and limits |
|---|---|
| Order | Owned status, tracking state, details, ten recent orders, delivery investigation and cancellation rules. No live carrier ETA |
| Refund | Eligibility, returns, replacement review, history and explicit pending proposals. The tool reports a recorded rejection and defers missing reasons to staff. Return conditions require review |
| Payment | Current payment, failed or disputed charge review, linked refund records and explicit synthetic payment. The schema has one payment per order. A second bank charge cannot be inferred |
| Knowledge | `PolicyReader.lookup(topic, principal)` returns a reference and text, or no evidence. `LocalPolicy` wraps curated FAQ entries. This is the integration point for a future retrieval service |
| Escalation | One ticket per workflow, optional verified order, evidence references, issue codes, priority, prescribed next step. No human notification |
| Verification | Match results to requested tasks, order IDs and evidence. Check receipt state, amount and success before rendering approved templates. Missing results or inconsistent receipts interrupt completion. No model-generated final prose |

Only explicit narrow payment or refund request grammar reaches chat writes. A refund request creates a pending record. Settlement is confined to the Phase 2 synthetic endpoint and an internal recovery test command. Business validation, locking, Decimal calculations and principal scope remain in deterministic services. Neither a prompt nor an LLM response supplies trusted identity.

## Provider boundary

The offline default uses deterministic rules and a mock that sends unrecognized requests to review. The `Provider` protocol supports injected responses. Groq and loopback Ollama adapters use HTTPX and the `plan_reads` JSON schema. The provider sees the filtered current message only. The graph handles references using local conversation metadata. Tool-call envelopes and plain structured JSON pass through the same validator. Provider errors become bounded categories. Optional fallback shares the original retry limit. Each HTTP timeout is capped at 15 seconds and the remaining workflow time. Missing usage data is unknown. Gemini remains optional in the original adapter. LiteLLM is outside the installed lock and was left out to preserve the verified environment. Live contracts still require evaluation.

## Single and multi modes

```mermaid
flowchart LR
    P[Identical input and validated plan] --> M{Mode}
    M -->|single| G[Generalist executes one task per wave]
    M -->|multi| S[Order, refund, payment, FAQ and escalation nodes]
    G --> B[Same scoped services and limits]
    S --> B
    B --> V[Shared verifier and ticket logic]
```

One generalist and the named specialists share the same handler implementation. This comparison measures scheduling and task allocation. It cannot isolate reasoning ability across multiple autonomous models. The iteration budget can affect long serial plans sooner.

## Trace

`POST /chat` includes workflow ID, mode, status, selected intents, events, counters, ticket ID, usage and latency. Each specialist event carries the actual dispatch wave, role, tool, dependencies, safe category, status and elapsed time. The UI renders the latest turn and browser token total. The API exposes persisted results on inspection. Log events omit order arguments, evidence, private text and reasoning. The workflow request key is hashed in step logs. Request middleware provides separate HTTP correlation. Use opaque session and request IDs. Avoid secrets in URLs. Logs and redaction are designed for local synthetic use.
