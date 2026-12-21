# LLM gateway

The application defaults to deterministic reads, commands and offline planning. The [dashboard launcher](FRONTEND_SETUP.md) forces offline inference. No model download, service discovery or network probe runs at startup.

## Control flow

1. The server selects providers in src/workflows/providers.py. A configured offline primary ignores fallback settings. The legacy read planner still accepts its existing Provider protocol.
2. Supervised and hybrid planning use Inference.generate. It reserves durable per-workflow attempt counters before admission. The gateway checks structured capabilities, time remaining and the circuit for each configured target. The v3 router still handles explicit commands independently and may skip inference entirely.
3. Ollama uses loopback and Groq uses its existing fixed HTTPS endpoint. HTTPX timeouts are bounded by the remaining deadline and the configured per-operation timeout. Late responses cannot authorize execution. A timeout does not imply remote cancellation.
4. Each response must pass structured parsing. The existing task, order, command and evidence checks remain authoritative. V3 restricts decisions to the offered slots. Unsupported decisions lead to clarification or escalation. Unsupported generated wording falls back to verified text. These outcomes retain the failed inference record.
5. The application revalidates permissions, cumulative policy and balances before settlement. No gateway decision can approve or execute a refund.

## Operator settings

Configure the API process explicitly when running outside the offline demo launcher.

| Variable | Behavior |
|---|---|
| RESOLVE_PROVIDER | offline by default. ollama requires an existing local OLLAMA_MODEL. groq requires explicit authorization, GROQ_MODEL and server-only GROQ_API_KEY |
| RESOLVE_INFERENCE | hybrid selects v3. supervised respects RESOLVE_LLM_VERSION. When unset, the older read-only adapter remains available |
| RESOLVE_LLM_STRUCTURED | schema, json or tools |
| RESOLVE_LLM_CAPABILITIES / RESOLVE_FALLBACK_CAPABILITIES | Comma-separated allowed formats per target. Default allows all three existing adapter formats. Restrict to verified model capabilities |
| RESOLVE_FALLBACK | Optional second authorized live provider. Leave empty to avoid provider switching. An offline fallback is ignored for a live primary |
| RESOLVE_ROUTE_COMPLEX | Set to 1 only to allow initial complex requests on the alternate. Default off |
| RESOLVE_LLM_RETRIES | Defaults to 0. Structured attempts limited by this value and the durable workflow budget |
| RESOLVE_LLM_TIMEOUT / RESOLVE_LLM_PORT | Default 60 seconds per HTTP operation and loopback port 11434 |
| RESOLVE_VERIFIED_PRICES | Optional operator-verified JSON described in [observability](OBSERVABILITY.md) |

Complexity uses multiple v3 slots, multiple answer blocks or at least 240 message characters. Initial complexity routing requires five seconds remaining. Capability mismatch or an open circuit can select a compatible configured alternate. Retryable faults include transport failure, timeout, throttling and malformed output. The legacy adapter uses the existing workflow retry limit and 15-second maximum. Explicitly configuring Groq as either target permits data to leave the machine. Keep both targets local or offline unless authorized.

Three consecutive transient failures open a process-local circuit for 30 seconds. A valid positive Retry-After on HTTP 429 or 503 starts a cooldown immediately, capped at one day. One probe is admitted at expiry. Healthy calls reset failures. Invalid schema and business rejections remain observable separately. State is local to the Python worker and is lost on restart.

## Comparison

The existing eval/experiment.py runner consumes the same Inference and Response interfaces. eval/compare.py still compares matched, approved diagnostic artifacts. See [regression gate](REGRESSION_GATE.md). No evaluation outcome enters runtime metrics. No LiteLLM dependency or additional hosted provider was introduced.
