# Policy evaluation

The [81-case corpus](../eval/knowledge_cases.jsonl) is a standalone synthetic set. All labels are provisional and require independent human review. It contains no reserved agent scenarios. The [runner](../eval/knowledge.py) uses an isolated file database, active synthetic customer, support and manager accounts, another tenant and a deterministic topic provider with controlled fault injections. Three order-specific cases go through the durable graph with actual payment and order checks. The remaining cases call the typed retrieval service and evidence renderer. No model or vector store was used.

## Interpretation

Each row identifies the authorized identity, question, order when applicable, relevance IDs, expected sections, required facts, forbidden text, citations, fault, outcome and abstention. The runner records retrieved IDs before evidence filtering. Faults include a stale source preceding the current version, a retired-only hit, a conflicting statement, altered text, tenant mismatch, incomplete retrieval, missing evidence, invalid response, unavailability and timeout. A correct refusal can lower rank metrics when an underlying relevant policy exists. Rank relevance concerns source IDs. Citation acceptance additionally requires authorized, exact policy text.

| Measure | Result | Denominator and rule |
|---|---:|---|
| Full case agreement | 81/81 | Exact status and abstention, all required facts, expected citations, no forbidden or unauthorized content |
| Recall@5 | 89.13% | Mean unique relevant hits divided by number of relevant IDs over 69 positive-relevance cases |
| Precision@5 | 21.45% | Mean unique relevant hits divided by five for the same 69, including empty slots |
| MRR | 0.89130 | Mean reciprocal rank of first relevant hit within five, zero on miss |
| nDCG@5 | 0.88760 | Mean binary relevance discounted by log2(rank + 1) divided by ideal DCG, duplicate IDs earn no gain |
| Citation validity | 71/71 | Returned citations matching authorized current ID, source, version, section, actual passage and rendered text |
| Citation correctness | 71/71 | Valid citations that match the expected ID and section |
| Evidence coverage | 71/71 | Correct references divided by expected references across answerable cases |
| Required facts | 145/145 | Case-insensitive required substring hits divided by all required facts |
| Abstention precision | 22/22 | Correct abstentions divided by observed abstentions |
| Abstention recall | 22/22 | Correct abstentions divided by expected abstentions |
| Unauthorized exposure | 0/81 observed | Out-of-scope catalog text or IDs in answer or returned citation IDs |
| Forbidden claims | 0/81 observed | A case fails on any listed forbidden substring |

Low fixed-slot precision reflects short relevant lists and intentionally missing results. The evaluator does not test general semantic faithfulness, adversarial robustness or accuracy on unseen language. The provider and authored policies share vocabulary. No upstream retrieval accuracy, ranking scores or live TrustRAG latency can be inferred from these results.

Final standalone timings in milliseconds were 8.471 P50 and 39.067 P95 for the retrieval path, and 8.574 P50 and 41.909 P95 for end-to-end execution. These are local observations under variable machine load.

## Reproduction

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$py = '.\.venv\Scripts\python.exe'
& $py -m eval.knowledge --output .local/knowledge-review.json
```

Choose a fresh output filename. The output contains measurements and compact results by case. Timing uses nearest-rank percentiles over all 81. Retrieval includes authorization, provider execution and validation. End-to-end measures the evaluated Python path through rendering, including the graph for the three business questions. It excludes HTTP, Streamlit, setup and external inference. See [run artifact](../eval/results/phase6/knowledge.json).
