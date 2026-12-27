# Durable conversation memory

> Phase 5 supersedes the historical identity and setup details below. Use [authenticated setup](LOCAL_DEVELOPMENT_SETUP.md), [current grant checks and cumulative policy](SECURITY_ARCHITECTURE.md) and [identity schema 0004](AUTHENTICATION.md).

> Historical design. Phase 4 adds revision 0003 and human review. The former direct mock settlement endpoint now submits a proposal. See [current policy](HUMAN_IN_THE_LOOP.md), [API](APPROVAL_API.md) and [approval recovery](APPROVAL_RECOVERY.md) for current behavior.

Use a dedicated local database at Alembic revision `0002`. The API and UI share records when configured with the same URL, demo scope and session alias. PostgreSQL is the target. File SQLite supports single-machine tests and demonstrations.

```mermaid
flowchart TD
    A[API or UI] --> I[Configured tenant and customer]
    I --> C[Scoped conversation and session alias]
    C --> M[Ordered user and assistant messages]
    C --> W[Workflow per request]
    W --> S[Retained LangGraph checkpoints]
    W --> E[Terminal output and counters]
    W -->|stable reference| T[Support ticket]
    W -->|stable key| B[Business services and idempotency receipts]
    B --> R[Payment, refund and audit records]
```

| Store | Authoritative data |
|---|---|
| `conversations` | Server-generated ID, owner-scoped session alias, active workflow, status, last verified order and payment, unresolved task references, timestamps |
| `conversation_messages` | Filtered chronological history, one row per role per workflow |
| `workflows` | Request fingerprint and result, owner, mode, limits, attempts, absolute deadline, lease, generation and error category |
| `workflow_checkpoints` | Bounded internal LangGraph state for interrupted execution |
| Existing business tables | Financial effects, refund receipts and ticket state. Always query these for current business facts |

A short write transaction locks the customer, checks the request key and claims an idle conversation. PostgreSQL uses row locks. SQLite serializes writers with `BEGIN IMMEDIATE`. Concurrent turns on one conversation receive a conflict. The assistant message, terminal response and release of the conversation commit together. A crash can leave a user turn awaiting [recovery](WORKFLOW_RECOVERY.md).

Queries use tenant and customer coordinates on every lookup. Composite foreign keys enforce scoped relationships. A session alias may exist independently for two customers. A successful unambiguous lookup supplies the next order reference. Multiple verified order IDs clear it. A missing or denied lookup cannot create a new trusted reference. The last payment is separately tracked. References are hints and services recheck ownership. “My other order” triggers clarification. Short order-number answers can continue pending reads. Complex mixed clarifications may need a restated request.

`RESOLVE_MAX_HISTORY` defaults to 12 pairs and `RESOLVE_MAX_CHARS` to 6000 characters, newest first during selection and chronological on return. The oldest included message may be truncated. These limits bound loaded context. They do not delete stored history. Separate retention controls apply to snapshots. The UI keeps a session alias in the URL and uses the database when reloaded. Its trace panel and running token counter are browser-session state.

## Example on a fresh synthetic store

```powershell
$base = 'http://127.0.0.1:8000'
$rid = [guid]::NewGuid().ToString('N')
$a = Invoke-RestMethod "$base/chat" -Method Post -ContentType 'application/json' -Body (@{message='Where is order 1001?'; request_id=$rid} | ConvertTo-Json)
$sid = $a.session_id
Invoke-RestMethod "$base/chat" -Method Post -ContentType 'application/json' -Body (@{message='Can I return it?'; session_id=$sid} | ConvertTo-Json)
Invoke-RestMethod "$base/v1/conversations/$sid"
```

Restart the server on the same database between calls to exercise persistence. The first reply reports delivery. The next checks eligibility for order 1001 and cites `faq.v1.return`. “What about my other order?” asks which order to use.

## Data handling

Filtering covers common credentials, bearer tokens, URLs, emails, phone and long card-like numbers, PIN and CVV patterns. Never enter real customer or payment data. Free-form text can retain personal information. No encryption layer, automated message expiry, erasure process, authentication or per-user browser isolation is provided. All local clients share one synthetic identity. Keep the application on loopback. Phase 2 process-local memory has no automatic import.

## Phase 9 refund conversations

The dashboard includes the displayed assistant workflow ID as `reply_to` on subsequent turns. The API checks the latest message under the conversation lock. A stale reply gets HTTP 409. A replay of the original request ID and payload returns its stored result. The workflow ID does not confer access.

An unfinished refund stores its known order and USD amount in the scoped conversation. For example, start with “I want a refund for order 1001”, then send “ten dollars”. An API client that omits the prompt ID for an amount-only answer gets a summary and can say “prepare” without repeating either detail. A proposal still requires the usual separate decision. “Cancel it” discards an unfinished draft. The existing approval reply endpoint handles yes and no on a proposal.

“Make it fifteen” and “use order 1006 instead” apply to the current prompt. The service rechecks the proposed order and payment, cancels the old request and creates a new one in one transaction. Failure leaves the original request unchanged by the edit. Its details page shows the current status. A successful replacement needs a new decision.

“It” uses a single current reference. “My other order” requires exactly one other previously verified order in this thread. The parser accepts a limited set of English phrases and USD amounts. Ambiguous choices trigger clarification. New conversations start without inherited references.

### Refund clarification and recovery

“Refund order 1001” now checks eligibility and asks for the refund size. “Full” requests the remaining balance for review. “Partial” asks for an exact amount. A reason such as damage or suspected fraud does not select a size. Dispute flags survive clarification. Tests that intentionally start with a full proposal now use “Full refund order 1001”. Historical evaluation examples and previously reported scores are unchanged.

A lone amount or order number prompts for an operation without opening a ticket. A conflicting order number paired with one exact amount keeps that amount while the customer selects the order. Conflicting amounts need clarification. A client without the displayed prompt ID must review the summary before preparing a request from an ambiguous selection.

The dashboard recognizes standalone replies such as “Yes, that sounds good”, “Sure, please proceed with the refund” and “No, I’ve changed my mind”. A bare “okay”, a condition or a mixed instruction cannot confirm a proposal. The server checks the latest approval, role and version. A failed edit links to the original request with its current status and an explicit cancellation option where permitted. That link is never a new confirmation prompt.
