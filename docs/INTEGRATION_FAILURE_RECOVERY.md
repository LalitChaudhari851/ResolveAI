# Integration failure and recovery

A service outage cannot establish a business success. A complete independent read can still be shown in a partial response. The graph may open its normal scoped support ticket. No MCP tool writes a ticket or financial transaction.

| Failure | Caller behavior | Recovery |
|---|---|---|
| Missing local attestation, key or service | Unavailable, no HTTP fallback | Verify isolated service and restart API |
| Connection failure | One retry by default, at most two | Check readiness, credentials and isolation |
| Slow read, HTTP error, redirect, malformed or oversized query response | Timeout, unavailable or invalid response. No answer from generated text | Review service compatibility and retry as a new read |
| Unauthorized topic, role or foreign source | No document content | Correct access through authorized administration only |
| Empty or retired-only evidence | Missing, no citations | Confirm approved current filenames and indexing |
| Wrong section, altered statement, conflicting evidence, incomplete topic set | Insufficient or conflict. No unverified statement | Review the catalog and upstream revision |
| Ambiguous input, unsupported topic | Clarify or abstain | Ask a specific store question |
| Unknown, duplicate, absent or changed MCP tool | Discovery or schema rejection | Align environment and pinned SDK, restart |
| RPC deadline or worker termination | Mark read unsuccessful. No transparent direct retry | Close failed bridge. Next authorized read starts a new child |
| Interrupted graph | Preserve durable state and operation ID | Authenticate and use existing workflow recovery |
| Duplicate resume | Reconcile persisted output | Compare original receipt and idempotency record |
| Membership change | Deny revoked authority | Reauthenticate, obtain fresh review where required |

```mermaid
flowchart TD
    Call[Validated read] --> Status{Verified evidence?}
    Status -->|yes| Reply[Render supported facts]
    Status -->|no| Error{Failure category}
    Error -->|access| Deny[Block and suppress content]
    Error -->|evidence| Abstain[Clarify or request support]
    Error -->|transport| Fail[Fail read and block dependent action]
    Fail --> Next[New authorized read initializes clean bridge]
    Error -->|graph interrupted| Recover[Reload checkpoint and authorization]
    Recover --> Receipt{Committed receipt?}
    Receipt -->|yes| Replay[Return original receipt]
    Receipt -->|no| Resume[Resume allowed steps with stable operation ID]
```

Initialization normally allows 45 seconds. An RPC allows up to 15 seconds with the graph budget checked at dispatch and after completion. Provider timeouts are per HTTP operation. Startup, database locks and cleanup may extend elapsed wall time. The bridge waits up to eight seconds for thread shutdown and refuses to reuse a still-running failed thread. A dropped shared pipe can affect other concurrent reads. No service guarantee is implied.

Use the [integration tests](DEMO_SCENARIOS.md) for interruption. They only terminate the child launched by the test. Never stop unrelated Python or PostgreSQL processes. For a real local failure inspect scoped workflow status, trace category and approval history before issuing another request. See [workflow recovery](WORKFLOW_RECOVERY.md) and [approval recovery](APPROVAL_RECOVERY.md).
