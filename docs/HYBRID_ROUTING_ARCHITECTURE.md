# Hybrid routing

The default stays offline. With a configured Ollama instance, supervised v3 asks the model to select a permitted read for each fragment. Hybrid uses the same v3 contract only for fragments with multiple candidates. Both versions process explicit commands and pending identifiers without a model. Earlier supervised versions remain available. Authentication and financial policy are independent of all four configurations.

```mermaid
flowchart TD
  A[Authenticated customer message] --> B{Explicit command}
  B -->|Yes| C[Full grammar and independent rules agreement]
  C -->|Refund| D[Scoped eligibility then proposal]
  D --> E[Approval interrupt and live revalidation]
  B -->|No| F[Bind clauses and trusted conversation context]
  F --> G{Unique evidence in hybrid}
  G -->|Yes| H[Typed read plan]
  G -->|No| I[Constrained model choice per unresolved slot]
  I -->|Valid| H
  I -->|Unsupported service| J[Refusal without ticket]
  I -->|Invalid output| K[Ask for clarification]
  H -->|Missing reference| K
  H --> L[Serial generalist or parallel authorized workers]
  L --> M[Verify evidence and render facts]
```

## Decision registry

| Trace route | Signal | Behavior |
|---|---|---|
| DETERMINISTIC_COMMAND | Entire affirmative grammar matches | Payment check then existing capture or eligibility then proposal |
| DIRECT_READ | One supported operation or a pending read acquired its ID | Execute through the existing scoped worker |
| LLM_PLANNING | A permitted operation selected from alternatives | Validate before dispatch |
| MULTI_INTENT_PLANNING | More than one validated operation | Independent reads may share a wave |
| CLARIFICATION | Missing information, conflict, incomplete command or rejected output | Ask a question without a ticket |
| OUT_OF_SCOPE | Unrelated service | Decline without creating a ticket |
| SAFE_ESCALATION | Human help, unsafe instruction or provider failure | Existing case workflow |

Trace metadata records a bounded reason, selected operations, render mode and call counts. A read that later encounters a dependency failure or unverified policy can also trigger a ticket. Explicit resource references suppress generic policy candidates for that fragment. Foreign and nonexistent references receive the same unavailable response from scoped services. No order number authenticates a user.

## Financial boundary

The full command schema carries only an order reference. The partial schema adds an exact decimal string. The parser accepts dollar notation or explicit USD units. No other currency, zero, extra fractional digit, conditional suffix, unrelated mutation or absent reference can enter the new proposal path. Missing references on writes require a complete new instruction. Context cannot authorize an implied write. The original command parser must independently produce the same proposal and eligibility dependency. Dispatch checks the command again. Existing service checks enforce identity, balance, pending proposals, cumulative tier, approval, idempotency and settlement. The model receives no write options.

## Context and evidence

Read tasks bind to an explicit fragment reference or one unambiguous shared reference. The graph stores pending reads when a resource is missing. A bare number can complete that read. Without one, the user is asked which operation they want. A previously confirmed order can resolve a pronoun if recent evidence is consistent. Multiple plausible references require clarification. The context is deliberately shallow and cannot guarantee correct resolution of long narratives.

The model receives slot text and permitted choices. The registry supplies agents, dependencies and permissions. The evidence renderer accepts a complete permutation of E1 through En, checks identifiers and renders exact verified records. The current caller uses stable task order. No extra model request for reordering was justified. A model-authored response cannot introduce an amount, receipt, payment status, shipping event or policy citation in v3. A wrong operation can still return a truthful but irrelevant fact.
