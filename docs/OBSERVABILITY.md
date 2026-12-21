# Runtime observability

The manager permission **metrics** gates both dashboard reads. SQL filters by the principal's tenant. Neither API accepts a tenant selector.

- GET /v1/dashboard/activity returns 25 workflows per page with prefix search, recorded specialist steps, transport, model details and evidence references. Workflow inspection separates the request reference, mode, route, prompt version and model attempts from business steps.
- GET /v1/dashboard/inference?days=30 summarizes up to the newest 500 instrumented workflows created within 1–365 UTC calendar days. Analytics follows its date selector. Agent Activity uses 30 days. The query projects only the inference JSON.

## Persistence

Run.finish commits an allowlisted projection in Workflow.settings.inference with the response. Existing JSON storage needs no migration or backfill. A paused workflow retains the initial measurement through approval resume. No duplicate inference observation is inserted on replay. The duration measures application execution to the initial response. It excludes subsequent human waiting time. A process failure before finish can lose observations. Attempt reservations remain durable.

Fields include internal workflow ID, hashed request references, execution and routing mode, stage and agent, model identifier, provider, prompt version, validation, error, retries, fallback, latency, observed provider health, usage and price when known. The projection omits messages, model content, tool arguments and results, credentials and private reasoning. Workflow retention and database access policies apply. Chat history is a separate protected business record.

## Interpretation

- Sent local and external attempts contribute to request volume, retry count, latency and error rate. Nearest-rank P50 and P95 use elapsed request milliseconds. Inference-only provider timing is separate where available. An HTTP response can fail validation.
- Offline rules, simulated transports and blocked admissions contribute no live usage. A failed provider request followed by a successful retry remains two attempts. Fallback counts include provider switches, admission reroutes and safe recovery. Provider health reflects the latest recorded observation by workflow creation order, with no background probe or uptime guarantee.
- Top tools count reserved task attempts linked to non-denied steps plus recorded successful ticket handoffs. This can include failed attempts. It is separate from settlement and ledger counts.
- Token and cost totals are unavailable if any included request is missing the required values. Configure RESOLVE_VERIFIED_PRICES as a JSON object keyed by provider/model, with two nonnegative decimal **strings** for USD per million input and output tokens in that order. Prices require operator verification. Decimal calculation occurs at capture time. No default prices or retrospective repricing are applied.
- The manager panels use runtime observations only. Benchmark results, past accuracy and synthetic transport estimates are excluded from live metrics.
