# Human review for synthetic refunds

> Phase 5 supersedes the historical identity and setup details below. Use [authenticated setup](LOCAL_DEVELOPMENT_SETUP.md), [current grant checks and cumulative policy](SECURITY_ARCHITECTURE.md) and [identity schema 0004](AUTHENTICATION.md).

[Windows demo](DEMO_SCENARIOS.md) · [State machine](APPROVAL_STATE_MACHINE.md) · [HTTP contracts](APPROVAL_API.md) · [Recovery](APPROVAL_RECOVERY.md)

## Approval workflow

```mermaid
flowchart TD
  C[Customer chat or refund command] --> S[Supervisor and refund specialist]
  S --> E{Owned, delivered and eligible?}
  E -->|No| B[Refuse, clarify or escalate]
  E -->|Yes| P[Determine USD level from verified facts]
  P --> A[Save immutable proposal and initial event]
  A --> W[Checkpoint then interrupt]
  W --> D{Scoped decision}
  D -->|Rejected, cancelled or expired| N[Close without settlement]
  D -->|Approved or confirmed| L[Claim and lock proposal, order and payment]
  L --> R{Fingerprint, actor, policy and balance still valid?}
  R -->|No| F[Require new review]
  R -->|Yes| T[Commit synthetic refund, balance, audit and receipt]
  T --> H[Reconcile receipt and update customer conversation]
```

The graph only proposes refunds for explicit commands. “Can I get a refund?” is an inquiry. “Refund order 1001” requests review of the full available balance. “Refund $12 for order 1006” requests a precise partial amount. “Refund order 1001 and explain the return policy” also asks the knowledge specialist for policy evidence. General natural-language combinations may still require separate turns.

## Decision rules

| Eligible USD amount or condition | Required step |
|---|---|
| Below 25.00 | Owning customer explicitly confirms the displayed proposal. The service can then process it automatically |
| 25.00 through 100.00 inclusive | Support agent or manager approves |
| Above 100.00 | Manager approves |
| Dispute language, a previous rejection or an open high-priority ticket for the order | Investigation only. Manager may reject and customer may cancel. A fresh review requires resolution of the underlying issue |
| Currency other than USD or inconsistent policy | No approval grant |
| Inaccessible order | Unavailable response, no disclosure of ownership |

The policy is deliberately narrow. Eligibility requires a delivered order and a paid or partially refunded payment. Existing legacy pending refunds block new settlements. Service logic compares total completed refunds against the payment counter. Risk checks are deterministic heuristics for fixtures, with no fraud model. No agent has an approval tool. Neither a free-form “yes” nor a customer confirmation grants reviewer privileges.

## Local identity

Approval interfaces require `RESOLVE_LOCAL_DEMO=1` and `RESOLVE_ENV=local`. The default role is `customer`. Run separate local processes for `support` or `manager`. The application selects the synthetic actor from the process role, tenant and customer. A reviewer is tenant-wide and distinct from any customer identity. Reviewers cannot chat as customers from their process. The approval API requires a loopback peer. Use `--no-proxy-headers` and bind both applications to 127.0.0.1. Streamlit checks the configured server address. Never forward these ports or publish the demo.

This is role simulation. Anyone with local access to the reviewer process can exercise that synthetic role. There are no logins or independent reviewer credentials. Do not put real records or secrets in the demo. Scope checks and the local flag are additional safeguards for development.

## Customer and reviewer

```mermaid
sequenceDiagram
  actor C as Customer
  participant G as Support graph
  participant DB as Persistent database
  actor R as Reviewer
  C->>G: Request an order refund
  G->>DB: Save proposal, workflow and conversation
  G-->>C: Waiting for review
  R->>DB: Open tenant queue and inspect evidence
  R->>DB: Submit decision, reason and version
  DB-->>G: Resume using persisted decision
  G->>DB: Revalidate and reconcile financial result
  C->>DB: Refresh history or refund requests
  DB-->>C: Receipt or reason for refusal
```

The waiting turn releases the conversation for follow-up questions. A later final result updates that turn's assistant message without overwriting subsequent conversation context. Refresh the customer view to read updates. There is no notification service.

Queue cards use persisted data. Approved counts every approval and explicit confirmation, including cases later invalidated. Approved value sums these authorizations per currency. Completed counts only reconciled refunds. Mean approval time runs from proposal creation to positive decision. Rejection rate divides rejections by positive decisions plus rejections. The dashboard uses dashes when a denominator or value is absent. Status filters operate on current request status. An approval usually passes through APPROVED quickly. History remains available on the completed row.

## Public write paths

- `POST /chat` and Streamlit invoke the same scoped graph. A model may propose only reads or escalation. Backend grammar and service checks protect refund proposals.
- `POST /v1/mock/refunds` now creates a review workflow. The exact command and key replay the stored workflow response. Direct settlement is unavailable through this endpoint.
- Customer confirmation and staff decisions load authoritative SQL state. Recovery cannot accept client-supplied decisions, amounts, thread bindings or arbitrary tool names.
- The original low-level `initiate_refund` writes only a legacy pending claim. It cannot settle money. Existing claims require separate reconciliation. No claim is automatically converted into an approval. Legacy synthetic payment capture remains subject to its existing pending-only service rules. Phase 4 approval policy covers refunds only.
- `simulate_refund` and the trusted sandbox recovery exercise remain internal Python test primitives. Public workflow resume refuses sandbox commands. Direct administrative database access and trusted Python execution are outside the application boundary.
