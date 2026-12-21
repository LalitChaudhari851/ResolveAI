# Local model configuration

Run from ResolveAI with the existing Windows Python 3.12 environment. No new model or provider dependency is required. The default application uses deterministic routing. The evaluation CLI explicitly creates the supervised provider. For a local model, keep both the model service and application on loopback.

## Inspect an existing server

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$py = '.\.venv\Scripts\python.exe'
$env:PYTHON_DOTENV_DISABLED = '1'
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
$env:STREAMLIT_BROWSER_GATHER_USAGE_STATS = 'false'
(Invoke-RestMethod http://127.0.0.1:11434/api/tags).models | Select-Object name,size
```

For an already installed Ollama without an active listener, use a separate PowerShell window. Use the existing local model directory. Do not pull a model. Use a free port and configure the CLI to match.

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$env:OLLAMA_HOST = '127.0.0.1:11439'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_NOPRUNE = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_CONTEXT_LENGTH = '2048'
ollama serve
```

Inspect `http://127.0.0.1:11439/api/tags` in the client window. Keep other model workloads idle. At the end, unload only the model on your dedicated listener and stop that server with Ctrl+C. Do not stop another user's service.

```powershell
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:11439/api/generate' -ContentType 'application/json' -Body '{"model":"llama3.2:latest","keep_alive":0}'
```

## Observed hardware and selection

A Core i5-13450HX exposed 16 logical processors. CIM reported 16,454,352 KiB visible system RAM and initially 872,512 KiB available. NVIDIA reported a 6,144 MiB RTX 3050 laptop GPU, initially 5,744 MiB free. GPU availability varied materially. There is also integrated Intel graphics. The default Ollama listener was unavailable. A dedicated, cloud-disabled Ollama 0.34.0 process served the installed models on port 11439. A separate sandbox process could not reach the listener, so the benchmark launched its client alongside the server.

| Installed tag | Approximate manifest layer size, MiB | Decision |
|---|---:|---|
| llama3.2:latest | 1926 | Selected. Smallest inspected chat candidate, 3.2B Q4_K_M. Server advertised completion and tools |
| phi3:latest | 2075 | Untested alternate |
| llama3:8b and llama3:latest | 4445 each | Less memory headroom |
| mistral:latest | 4170 | Less memory headroom |
| qwen3-coder:latest, qwen3-coder-32k:latest, claude-sonnet-4-5:latest | 17697 each | Too large for this run. Names are local tags, provenance unverified |
| all-minilm:latest, nomic-embed-text:latest | 44 and 262 | Embedding tags excluded from chat |

The selected model advertises a 131072-token maximum. Tests fixed 2048 context tokens, two CPU threads, seed 42, one request at a time, temperature 0 and 192 generated tokens per benchmark call. The probe reported 2,317,730,446 bytes of VRAM for this model. A native function probe selected lookup and correctly extracted synthetic ID 4826. Both cold and warmed JSON probes returned the correct integer. Native support for a single probe does not establish reliability for arbitrary tool schemas. The paired trials use constrained JSON over /api/chat and execute typed tools on the server.

## Optional application integration

In the API terminal from the [authenticated setup](LOCAL_DEVELOPMENT_SETUP.md), set these values before starting Uvicorn. The server requires a signing key and a migrated isolated database as before.

```powershell
$env:RESOLVE_PROVIDER = 'ollama'
$env:RESOLVE_INFERENCE = 'supervised'
$env:OLLAMA_MODEL = 'llama3.2:latest'
$env:RESOLVE_LLM_PORT = '11439'
$env:RESOLVE_LLM_VERSION = 'v2'
$env:RESOLVE_LLM_STRUCTURED = 'schema'
$env:RESOLVE_LLM_TIMEOUT = '140'
$env:RESOLVE_MAX_SECONDS = '300'
$env:RESOLVE_LLM_RETRIES = '0'
```

RESOLVE_LLM_TEMPERATURE accepts 0–2, MAX_TOKENS under the same prefix accepts 32–1024, TIMEOUT accepts positive seconds through 600, RETRIES accepts 0–5 and STRUCTURED accepts schema, json or tools. Workflow limits remain upper bounds. The default prompt version is v1 for reproducibility. To restore the standard offline application, set RESOLVE_PROVIDER to offline. Explicit supervised inference does not use the older fallback chain.

The optional Groq adapter uses HTTPX with its configured model and GROQ_API_KEY. Hosted evaluation requires explicit consent and a second CLI opt-in. No hosted call was authorized or run. The original Gemini adapter remains optional in the legacy path. No OpenAI account, LiteLLM or external judge is required.
