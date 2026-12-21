# Authorization and identity across the pipe

ResolveAI authenticates browser sessions in FastAPI. Its graph uses the existing customer identity. A customer role, active tenant membership, linked customer, unexpired session and [tool-specific permission](MCP_TOOL_REGISTRY.md) are required. Staff review uses existing authenticated approval APIs. A service API key never grants user permissions.

```mermaid
flowchart TD
    List[Server capabilities and tool list] --> Match{Exact approved definitions?}
    Match -->|no| Stop[Deny without direct fallback]
    Match -->|yes| Request[Graph or trusted client request]
    Request --> Args{Strict arguments and allowed operation?}
    Args -->|no| Stop
    Args -->|yes| Live{Current customer permission?}
    Live -->|no| Stop
    Live -->|yes| Sign[Bind identity and request in private metadata]
    Sign --> Proof{Valid and unused proof?}
    Proof -->|no| Stop
    Proof -->|yes| SQL[Reload session, role and membership]
    SQL --> Scope{Resource belongs to caller?}
    Scope -->|no| Stop
    Scope -->|yes| Read[Read and verify evidence]
    Read --> Check{Live authorization and response binding?}
    Check -->|no| Stop
    Check -->|yes| Accept[Verified result]
```

## What crosses the boundary

- The fixed child receives its database connection, a random per-start binding key and selected local provider settings in its environment. No shell, JWT signing key or model provider token is required. The TrustRAG credential remains server-side. Treat the child as trusted application code.
- SDK request metadata contains a short-lived HMAC-SHA256 binding over the actor references, session reference, correlation, timestamp, nonce, tool and validated arguments. It is separate from the tool schema. Replay protection is per worker and expires after 30 seconds. Restart generates a new key. This mechanism is local to the private pipe and does not implement remote OAuth.
- The client and worker independently reload current grants. Each request reconstructs its own frozen identity. Owned queries use tenant and customer filters. A foreign or missing resource returns no private data. The client checks the operation, required fields, requested resource and evidence. Policy text must match the current catalog exactly.
- Authenticated permission checks apply again on subsequent reads and workflow recovery. A paused refund also requires the existing reviewer checks. Independent parallel reads do not share mutable user state.

## Human approval

```mermaid
sequenceDiagram
    participant C as Customer
    participant G as LangGraph
    participant K as Read boundary
    participant A as Approval service
    participant H as Staff
    participant D as SQL store
    C->>G: Damaged headphones and return question
    G->>K: Owned details, eligibility and scoped policy
    K-->>G: Facts and approved citations
    G-->>C: Explanation only
    C->>G: Explicit refund request with order
    G->>K: Recheck eligibility
    G->>A: Direct proposal
    A->>D: Persist proposal and pause
    H->>A: Authenticated decision
    A->>D: Lock and recheck authority, cumulative balance and operation key
    alt Allowed and no receipt
        A->>D: Commit one synthetic effect, audit and receipt
    else Existing receipt or failed checks
        A->>D: Reconcile or block
    end
    A-->>C: Scoped status and receipt if committed
```

The configured cumulative exposure policy remains authoritative. Below $25 the customer must confirm. From $25 through $100 support or a manager must approve. Above $100 a manager must approve. Suspicious operations require investigation. Retrieved evidence cannot change these thresholds, create a decision or authorize settlement.

## Residual risks

A subprocess inherits the operating system trust of its parent. There is no OS sandbox, separate read-only database role, external identity federation or independent assurance against a compromised local host. The child receives database credentials through its environment. Avoid process dumps and environment logging. Limit this setup to the isolated local environment. The private protocol is unsuitable for multi-host access without a separate transport and authentication design.
