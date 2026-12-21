# Direct and MCP comparison

The [runner](../eval/mcp_benchmark.py) executes 20 positive read plans and four expected denials per repetition. The registry validates each plan. Both transports share the same synthetic database, authenticated principal, permission rules and read-only dispatcher. The benchmark adds an owned support ticket before either transport runs. The negative cases cover unavailable orders, a foreign payment, a restricted policy and tenant-specific metadata.

The direct arm invokes the shared Python dispatcher without serialization or a subprocess. The MCP arm uses the SDK, the real stdio child, private authorization metadata, a separate engine, current session checks and structured response validation. The direct arm normalizes an unavailable resource exception into the same public denial. This isolates the transport and extra checks. It is not a latency estimate for a browser request or a comparison against a different planner.

## Final standalone run

| Metric | Direct | MCP |
|---|---:|---:|
| Successful reads | 80/80 | 80/80 |
| Expected denials | 16/16 | 16/16 |
| Business checks correct | 96/96 | 96/96 |
| Warm P50 | 16.93 ms | 342.61 ms |
| Warm P95 | 35.38 ms | 513.77 ms |
| Cold SDK initialization | N/A | 11,063.52 ms |
| Parent Python peak allocations in separate pass | 46,960 B | 93,535 B |

All 96 paired payloads and evidence lists were equivalent and all 96 authorization outcomes agreed. Warm MCP median was about 20.2 times the direct median. One process served every measured RPC, avoiding 95 extra launches compared with restarting per call. The compact JSON proxy took 0.0619 ms P50 and 0.1592 ms P95 for 133 and 412 bytes respectively. The difference in overall latency includes protocol handling, scheduling, validation and extra database checks. These measurements cannot isolate the cost of any one component.

All ten paired deterministic hybrid scenarios also matched without inference. Each mode exercised multi-intent reads, general and order-specific policy, denied access and clarification. The process interruption integration test checked containment and reconnection independently.

Latency varied substantially on this host. An earlier standalone run before the final error-classification and eligibility refinements measured 4.17 ms direct and 74.19 ms MCP median. The table reports the final run after PostgreSQL shutdown, including the slower results. Avoid extrapolating these measurements to a production workload.

## Method

- Start the process, initialize, negotiate and validate all schemas once. Record one cold sample. Warm both paths before sampling. Alternate order across repetitions.
- Measure wall time from the validated plan through completion. Include access checks. Compare status, typed business payload and evidence, excluding variable transport metadata. Independently check expected status and key business fields. A successful denial counts toward outcome correctness, separately from positive tool success.
- Report nearest-rank P50 and P95 over all warm calls including expected denials. Time a compact JSON encode and decode of the normalized name, arguments and result separately. This proxy excludes full MCP framing, metadata and SDK schema checks.
- Measure peak traced Python allocations in the parent over an extra pass per arm, outside timing. Child RSS, native memory, total CPU and steady-state load are unmeasured. Reuse saves repeated launches. A single startup observation cannot predict cold-start tails.
- Run additional deterministic hybrid graph checks in single and multi modes after the measurements. Compare status, response, route and ordered tools, require the configured transport, check key expected facts and reject inference calls. No model benchmarks or reserved scenarios are used.

## Reproduce

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$py = '.\.venv\Scripts\python.exe'
& $py -m eval.mcp_benchmark --repeats 4 --output .local/transport-review.json
```

Use a new output file and run separately from PostgreSQL or model workloads. See [results](../eval/results/phase6/mcp.json). The process-interruption and timeout checks are in [the integration suite](../tests/integration/test_protocol.py), separate from successful-call timing. A dead pipe causes a failed read and no direct bypass. A later authorized read can open a new process.

## Decision

Keep direct execution as the default. A separate protocol is useful for explicit capability discovery, controlled contracts and isolating a reader process. A fixed worker using the same application code and underlying database offers limited independent service isolation. Use the optional transport where the integration benefit warrants a second interpreter and more checks.
