# Checkpointing and recovery

> Phase 5 supersedes the historical identity and setup details below. Use [authenticated setup](LOCAL_DEVELOPMENT_SETUP.md), [current grant checks and cumulative policy](SECURITY_ARCHITECTURE.md) and [identity schema 0004](AUTHENTICATION.md).

> Historical design. Phase 4 adds revision 0003 and human review. The former direct mock settlement endpoint now submits a proposal. See [current policy](HUMAN_IN_THE_LOOP.md), [API](APPROVAL_API.md) and [approval recovery](APPROVAL_RECOVERY.md) for current behavior.

The project pins LangGraph 1.0.10 and the already constrained `langgraph-checkpoint` 4.4.1. `ScopedSaver` implements the synchronous BaseCheckpointSaver interface for the same SQLAlchemy PostgreSQL or file SQLite engine. Each server-generated workflow ID is a thread ID. A conversation can have many threads. The saver rejects other thread IDs and nested namespaces, checks owner and generation, and uses the LangGraph serializer for internal snapshots. Keep the DB trusted. There is no public checkpoint upload or arbitrary rewind endpoint.

## Commit and replay

```mermaid
sequenceDiagram
    participant G as Graph
    participant S as Scoped saver
    participant F as Refund service
    participant D as Business database
    G->>S: Save dispatch with stable workflow ID
    G->>F: Scoped command and workflow key
    F->>D: Atomically commit refund, audit, balance and receipt
    D-->>F: Committed
    G--xS: Failure before next checkpoint
    G->>D: Reclaim interrupted or expired lease
    G->>S: Load last complete step
    G->>D: Revalidate owner and read stored receipt
    D-->>G: Same refund ID and amount
    G->>S: Save verified result
    G->>D: Commit assistant message and terminal output
```

A workflow has at most one financial command. Both pending and mock settlement use `workflow:<workflow_id>` scoped by tenant, customer and operation. Recovery rechecks order and payment ownership and reads the committed Phase 2 receipt before spending another tool attempt. Receipt recovery is possible even after deadline expiry. Without a receipt the original limits and service safeguards apply. Ticket creation is unique per workflow. The synthetic payment command locks its rows, requires pending state for a fresh capture and stores a workflow receipt with its audit event. Recovery checks method and order before using the receipt.

Each synchronous checkpoint represents a complete graph step. Intermediate task writes are intentionally discarded. Failed waves replay as a unit. Reads may repeat, mutations run individually. Retain the latest `RESOLVE_MAX_SNAPSHOTS` per workflow, default 3. Terminal snapshots are removed when output commits unless `RESOLVE_KEEP_FINISHED_CHECKPOINTS=1`. There is no automatic age-based sweep of abandoned conversations. The saver supports this graph's synchronous path only.

## Failure handling

```mermaid
flowchart TD
    A[Reserve iteration or attempt] --> B{Within persisted limits?}
    B -->|no| F[Record safe failure]
    B -->|yes| W[Execute registered operation]
    W -->|transient failure| R{Retries left?}
    R -->|yes| A
    R -->|no| F
    W -->|denied| D[Generic unavailable result]
    W -->|success| J[Join verified results]
    F --> J
    D --> J
    J --> P{Unresolved work?}
    P -->|yes| T[One scoped review ticket]
    P -->|no| E[Finish]
    T --> E
    W -->|unexpected graph interruption| I[Inspect and resume last safe step]
```

Counters are reserved before calls. Defaults allow five execution waves, ten provider attempts, fifteen specialist attempts, two retries per operation and 60 seconds wall time. Recovery increments the lease generation and retains spent attempts and the original deadline. Generation checks fence stale graph state saves. The graph also has a recursion cap. Timeouts suppress late read answers. Synchronous calls already underway may finish after the deadline. Bookkeeping, contextual product lookup, receipt reads and final ticket handling are outside the specialist attempt counter.

## Inspect and resume from PowerShell

Use an explicit opaque request ID for the original chat turn. With `$base` and `$rid` from the [conversation example](CONVERSATION_MEMORY.md), run the following even if the original response was lost.

```powershell
$w = Invoke-RestMethod "$base/v1/requests/$rid"
$wid = $w.workflow_id
Invoke-RestMethod "$base/v1/workflows/$wid"
Invoke-RestMethod "$base/v1/workflows/$wid/resume" -Method Post
```

A completed response replays unchanged. An interrupted run can resume immediately. After process loss the initial running lease expires five seconds after the original deadline. A competing claim receives HTTP 409. A different payload with the same owner and request key conflicts. A foreign workflow is unavailable. The UI also exposes a resume button for active conversations. Recovery is explicit. No background worker watches stalled workflows.

The integration tests inject a checkpoint exception after a real synthetic business commit, close connections, expire the budget and reconstruct the graph. Assertions cover stored refund count, original ID, balance, receipt, audit, terminal replay and checkpoint cleanup on both engines. This simulates the failure boundary. It does not exercise OS power loss or distributed failover.
