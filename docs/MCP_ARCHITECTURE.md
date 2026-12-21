# Local MCP architecture

ResolveAI uses the [official Python SDK](https://github.com/modelcontextprotocol/python-sdk), pinned to 1.30.0. The implementation uses ClientSession, stdio_client, low-level Server, request metadata and structured results. A real child interpreter runs the server. It does not open a network listener. One process per active database engine keeps the four tool groups together because they use the same business services and security boundary. The [registry](MCP_TOOL_REGISTRY.md) is closed. Keep the direct backend for routine use.

## System

```mermaid
flowchart TB
    Browser --> Streamlit
    Streamlit -->|authenticated HTTP| API[FastAPI]
    API --> IAM[Live sessions and RBAC]
    IAM --> Graph[Durable LangGraph]
    Graph --> Router[Offline or supervised v2/v3 or hybrid]
    Router --> Specialists
    Specialists -->|reads| Adapter[Transport selection]
    Adapter --> Direct[Direct handlers]
    Adapter --> Client[MCP client]
    Client -->|private stdio| Worker[Read server]
    Worker --> Shared[Registry and specialists]
    Direct --> Shared
    Shared --> Knowledge[Evidence validation]
    Knowledge --> FAQ
    Knowledge --> Synthetic[Pinned synthetic corpus]
    Knowledge -.-> Trust[Optional local TrustRAG]
    Shared --> Repos[Scoped repositories]
    Specialists -->|explicit actions| Actions[Approvals and business services]
    API -->|authorized reviewer| Actions
    Actions --> Repos
    Repos --> SQL[(SQLite or PostgreSQL)]
    Graph -->|checkpoints| SQL
    IAM --> SQL
    Graph --> Verify[Verified response and trace]
    Verify --> API
```

The optional policy planner recognizes specific multi-topic queries before supervisor inference. It can add reads and clarification only. The established action grammar, financial command validation, counters, audit and mutation paths remain in the graph. Ambiguous orders require clarification. Unknown content, unavailable dependencies and denied reads cannot supply successful evidence. Historical FAQ and direct operation are defaults. The enterprise planner changes routing when enabled, so historic hybrid scores do not measure this configuration.

## Transport

```mermaid
sequenceDiagram
    participant A as Graph worker
    participant C as Bridge event loop
    participant S as Python stdio server
    participant B as Business service
    A->>C: Validated read and live principal
    opt First use
        C->>S: Start fixed module and initialize
        S-->>C: Server name and capabilities
        C->>S: tools/list
        S-->>C: Tool definitions
        C->>C: Require exact registry equality
    end
    C->>S: tools/call with request proof in metadata
    S->>S: Authenticate context and validate input
    S->>B: Run scoped read on worker thread
    B-->>S: Typed evidence
    S-->>C: Structured content
    C->>C: Recheck principal and result binding
    C-->>A: Result and timings
    A->>C: API shutdown
    C->>S: Close private pipe
```

A synchronous graph call schedules an SDK coroutine on the bridge thread. The startup lock protects initialization. Calls can overlap while awaiting replies. The worker owns a separate SQLAlchemy engine and reusable provider. Use file SQLite or an isolated PostgreSQL database accessible to both processes. Process-local SQLite memory cannot be shared. The interpreter and module path come from ResolveAI. No model, URL argument or user-supplied shell can select an executable. Shutdown runs through API lifespan or process exit. Restart the API after provider or database changes.

## Independent and dependent reads

```mermaid
sequenceDiagram
    participant G as Graph
    participant O as Order specialist
    participant F as Refund specialist
    participant K as Policy specialist
    participant R as Read boundary
    G->>G: Validate plan and reserve wave budget
    par Owned order
        G->>O: Details
        O->>R: get_order_details
    and Eligibility
        G->>F: Return check
        F->>R: check_return
    and Damage guidance
        G->>K: Damage
        K->>R: search_policy
    end
    R-->>G: Evidence joined by task index
    G->>G: Verify evidence and checkpoint
    opt Explicit refund turn
        G->>R: check_refund_eligibility
        R-->>G: Owned balance
        G->>G: Propose directly only after successful prerequisite
    end
```

The generalist processes one ready task per wave. Parallel mode dispatches independent reads first. A failed prerequisite blocks its dependent action. The approval service revalidates the database, cumulative policy, current authority and idempotency under locks. No document or MCP call can set an approved balance.

## Diagnostics

Events retain workflow context, agent, route, operation, backend, server/discovery state where applicable, result, authorization, elapsed times, evidence identifiers, citation metadata, validation status and failure category. Policy traces include retrieved count, retry count and citations. The workflow holds total duration, model usage and retries. The transport correlation is a digest of the workflow request ID. Streamlit reads the scoped trace. Credentials, raw proof metadata, returned upstream answers and private reasoning are excluded. See [authorization](MCP_AUTHORIZATION.md), [failure recovery](INTEGRATION_FAILURE_RECOVERY.md), [benchmark](MCP_BENCHMARK.md) and [setup](LOCAL_DEVELOPMENT_SETUP.md).
