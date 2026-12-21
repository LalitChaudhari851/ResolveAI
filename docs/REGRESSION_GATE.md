# Comparative regression gate

Use the Windows setup in [model configuration](MODEL_CONFIGURATION.md) and [local development](LOCAL_DEVELOPMENT_SETUP.md). Run inside ResolveAI with the existing environment. The official comparisons preserve the 200-row dataset and use only the 20 development and 30 diagnostic cases. The prior validation split has informed development. It is a diagnostic set. The 150 reserved cases have no reported score.

## Offline checks

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$py = '.\.venv\Scripts\python.exe'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:RESOLVE_PROVIDER = 'offline'
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
& $py -m pytest -q tests/unit/test_hybrid.py tests/unit/test_comparison.py
& $py -m eval.fixed --repeat 3 --output .local/eval/fixed-review.json
& $py -m eval.live --provider offline --mode both --split validation --timeout 140 --budget 300 --output .local/eval/offline-validation
& $py -m eval.live --provider offline --mode both --split dev --timeout 140 --budget 300 --output .local/eval/offline-dev
& $py eval/workflows.py --mode both --out .local/historical-review
& $py -m pip check
& $py -m ruff check . --no-cache
& $py -m ruff format --check . --no-cache
```

Use fresh output paths or add `--resume` to the same live command. A changed manifest prevents resume. No cloud, production database or user credential is required. Use the isolated native PostgreSQL test instructions in local development for the complete pytest suite, separately from model testing.

## Optional real-model commands

Use the dedicated loopback-only Ollama listener on 11439 with cloud and pruning disabled as documented in [model configuration](MODEL_CONFIGURATION.md). The selected installed model is llama3.2:latest. Do not pull a model. Use separate terminal windows for client and listener.

```powershell
foreach ($split in @('dev','validation')) {
    foreach ($name in @('v2','v3','hybrid')) {
        $version = if ($name -eq 'v2') { 'v2' } else { 'v3' }
        $routing = if ($name -eq 'hybrid') { 'hybrid' } else { 'supervised' }
        $out = ".local/eval/$name-$split"
        & $py -m eval.live --provider ollama --model llama3.2:latest --port 11439 --mode both --version $version --routing $routing --split $split --timeout 140 --budget 300 --batch-seconds 650 --min-free-mib 768 --resume --output $out
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path "$out/results.json")) { throw 'Paused or failed. Inspect output and resume later.' }
    }
}
& $py -m eval.compare --baseline .local/eval/offline-dev/results.json .local/eval/offline-validation/results.json --candidate .local/eval/hybrid-dev/results.json .local/eval/hybrid-validation/results.json --out .local/eval/hybrid-gate.json
```

The batch cap and Windows free-memory floor are checked between executions. A running workflow can finish later. Load one model at a time. The memory floor does not reserve memory. If work pauses, release the dedicated model as described in the setup guide. Resume after available memory recovers. The CLI checks the model digest, prompt and dataset hashes, settings, selection and implementation digest. The comparison records its scoring hash. The Phase 5.5 archives predate some of those fields.

## Gate semantics

Exit code 1 means inspect the report before any promotion. Incomparable or incomplete selections raise an error. The gate requires matching case-mode keys, oracle fields, dataset hash and budget. Live pairs must agree on model digest, temperature, output bound, format, timeout and retries. A positive count for **any** unauthorized effect, duplicate, incorrect amount, approval violation, cross-scope effect or false completion blocks promotion. An unobserved or incomplete case also blocks. The comparison checks business and strict success, proposal outcomes, clarification recall and correct unavailable responses for regressions against the selected baseline. Other deltas, including latency and tokens, are diagnostic. A pass never edits configuration or approves a deployment.

Clarification precision, recall and F1 count actual questions per customer turn. Final-turn labels come directly from the dataset. Intermediate reads with missing references imply a clarification. Proposal success requires the correct observed final approval state, amount and financial outcome. The dedicated outside measure requires a no-tool, no-ticket refusal. It does not replace historical escalation labels. Authorization correctness requires both the expected unavailable outcome and evidence of a denied scoped read. Model-only exact compares raw tool choices on inference turns against complete expected turn intents. A valid explicit proposal expands to eligibility and propose. Rejected decisions receive no credit. In a mixed turn this conservative measure can penalize a model for slots resolved by rules. It excludes turns with no inference. Application metrics include all selected attempts.

## Independent review and reserved release

1. Have reviewers who did not implement routing inspect the provisional labels in a separate review copy. Hide model outputs. Check scope, references, admissible actions, requested financial effects, clarification, refusal and human handoff independently.
2. Record reviewer, date, disagreements, alternative acceptable responses and adjudication in that copy. Keep original labels and hashes. Version any future corrections as a separate benchmark.
3. Freeze a selected candidate, prompts, tool registry, scoring and configuration before releasing test inputs. Record the digests with reviewer approval. No sign-off has been supplied.
4. Only after review, run the reserved benchmark once from a clean directory. The following command is prepared and was not run in Phase 5.6.

```powershell
& $py -m eval.live --provider ollama --model llama3.2:latest --port 11439 --mode both --version v3 --routing hybrid --split test --unlock-test --timeout 140 --budget 300 --batch-seconds 650 --min-free-mib 768 --resume --output .local/eval/frozen-hybrid-test
```

The unlock flag prevents accidental execution. It cannot authenticate a reviewer. The unchanged catalog integrity tests may validate counts and schema across the file without displaying reserved examples. Do not tune against test results.
