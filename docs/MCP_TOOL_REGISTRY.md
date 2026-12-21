# Registered tools

The [registry](../src/protocol/registry.py) supplies the only allowed definitions to [both peers](../src/protocol/wire.py). One server named `resolveai-reads` exposes 20 read-only operations. Every operation requires a live customer session, has a 15 second RPC ceiling, zero automatic RPC retries and no approval or financial execution capability. The HTTP provider has a separate connection retry limit. Discovery does not add tools or planner actions.

| Group | MCP name | Argument | Grant | Scope and result | Graph task |
|---|---|---|---|---|---|
| Orders | get_order_status | order_id | orders | Owned state | status |
| Orders | get_order_details | order_id | orders | Items, date and total | details |
| Orders | get_order_history | none | orders | Latest ten owned orders | history |
| Orders | get_shipping_status | order_id | orders | Recorded state, no carrier ETA | track |
| Orders | check_cancellation_eligibility | order_id | orders | State and before-shipment eligibility | cancel |
| Orders | inspect_delivery | order_id | orders | State for investigation | investigate |
| Payments | get_payment_status | order_id | payments | Owned payment and balance | payment |
| Payments | get_payment_history | order_id | payments | Recorded payment, claims and reviews | transactions |
| Payments | check_refund_eligibility | order_id | refund.request | Eligibility and available balance | eligibility |
| Payments | get_refund_status | order_id | refund.request | Claims and latest reviews | refund_status |
| Payments | inspect_payment_discrepancy | order_id | payments | Evidence from the single stored payment | reconcile |
| Payments | check_replacement | order_id | refund.request | Owned state for manual review | replacement |
| Payments | check_return | order_id | refund.request | Eligibility and verified policy | return |
| Knowledge | search_policy | topic | chat | Approved scoped evidence | policy |
| Knowledge | retrieve_policy_evidence | source | chat | Applicable passage and metadata | Explicit client |
| Knowledge | get_authorized_source_metadata | source | chat | Metadata after verification | Explicit client |
| Knowledge | check_knowledge_health | none | chat | Boolean readiness | Explicit client |
| Support | get_ticket_status | ticket_id | tickets.read | Owned ticket state | Explicit client |
| Support | get_authorized_ticket_history | none | tickets.read | Latest twenty owned tickets | Explicit client |
| Support | prepare_escalation | order_id | chat | Advisory owned status summary, no ticket created | Explicit client |

Order and ticket identifiers are positive integers. The topic is 1–600 characters. Source accepts a catalog-style filename such as `return-t0-v2.md`. No filesystem path or arbitrary key is accepted. Arguments forbid extra fields. The structured Reply envelope carries the tool, outcome, typed data, evidence references, telemetry and optional safe error. Required fields depend on the operation. Successful evidence must bind to the requested resource. Receipts, user identities, bearer credentials and approval inputs have no place in tool arguments.

The graph has fourteen registered read mappings. Six additional calls are available through the trusted Python client. An agent cannot expand its vocabulary through protocol discovery. Ticket creation, cancellation decisions, approval, refund proposals, settlement and payment mutations stay inside ResolveAI. There is no payment processor ledger, carrier API or ticket write connector.

Inspect the configured JSON Schemas locally with PowerShell.

```powershell
$py = '.\.venv\Scripts\python.exe'
$env:PYTHON_DOTENV_DISABLED = '1'
& $py -c "from src.protocol.wire import definitions; print(*[t.model_dump_json(exclude_none=True) for t in definitions()],sep=chr(10))"
```
