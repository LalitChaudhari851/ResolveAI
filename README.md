# ResolveAI

**React support workspace** · [Run locally](docs/FRONTEND_SETUP.md) · [Dashboard and API](docs/REACT_DASHBOARD.md) · [Screenshots](docs/screenshots/)

Use the React interface for authenticated orders, conversations, refund reviews, operations and administration. The Streamlit client remains available on the same FastAPI service.

[Dashboard results](docs/PHASE_8_IMPLEMENTATION_REPORT.md) · [Gateway results](docs/PHASE_7_IMPLEMENTATION_REPORT.md) · [Provider configuration](docs/LLM_GATEWAY.md) · [Operational metrics](docs/OBSERVABILITY.md)

Managers can inspect measured requests and tool activity in Analytics and Agent Activity. The demo is offline by default. No hosted credentials are needed.

**Phase 6 · Cited policies and optional read-only MCP tools**

[Phase 6 results](docs/PHASE_6_IMPLEMENTATION_REPORT.md) · [PowerShell setup](docs/LOCAL_DEVELOPMENT_SETUP.md) · [Seven demonstrations](docs/DEMO_SCENARIOS.md) · [TrustRAG compatibility](docs/TRUSTRAG_INTEGRATION.md) · [MCP architecture](docs/MCP_ARCHITECTURE.md)

The default configuration uses direct reads and the existing FAQ. For the isolated demonstration choose the synthetic provider and local MCP transport. One private stdio process exposes 20 approved reads. Financial operations stay in the authenticated application. The TrustRAG adapter has contract tests only. A live isolated service and independent knowledge labels remain outstanding.

**Phase 5.6 · Hybrid support routing and controlled local comparisons**

[Phase 5.6 results](docs/PHASE_5_6_IMPLEMENTATION_REPORT.md) · [Hybrid routing](docs/HYBRID_ROUTING_ARCHITECTURE.md) · [Run the comparison](docs/REGRESSION_GATE.md)

The optional hybrid planner uses deterministic commands and scoped reads when the instruction is clear. It sends unresolved language to a constrained local model. The application still defaults to offline execution. The 30 validation cases are known diagnostics. All reserved test cases remain locked.

**Phase 5.5 · Local model evaluation for authenticated support**

The standard app runs offline. An opt-in supervisor can propose tasks and compose evidence-bound answers with an installed Ollama model. The paired pilot exposed missed refund requests and produced no consistent evidence for choosing multi-agent execution by default.

[Measured results](docs/PHASE_5_5_IMPLEMENTATION_REPORT.md) · [Reproduce the benchmark](docs/REAL_MODEL_EVALUATION.md) · [Inspect the misses](docs/FAILURE_ANALYSIS.md)

A customer requests a refund in LangGraph chat. A reviewer signs in separately, inspects scoped evidence and records a decision. The service rechecks current permissions, cumulative risk and payment balance before committing a synthetic refund. Both users can retrieve the same receipt.

[Start on Windows](docs/LOCAL_DEVELOPMENT_SETUP.md) · [Walk through a review](docs/DEMO_SCENARIOS.md) · [Phase 5 evidence](docs/PHASE_5_IMPLEMENTATION_REPORT.md)

Run one FastAPI server and one Streamlit server on loopback. Use separate browser sessions for different accounts. Choose fresh passphrases with the interactive bootstrap command. No demo role variable authenticates a user. Migration 0004 preserves existing data without issuing accounts. Use an isolated development database and the offline provider. This build is for private synthetic exercises only.

## Engineering guides

- [Authentication and setup](docs/AUTHENTICATION.md), [session lifecycle](docs/SESSION_MANAGEMENT.md) and [permission matrix](docs/AUTHORIZATION_MATRIX.md)
- [Security architecture and cumulative approvals](docs/SECURITY_ARCHITECTURE.md), [threat model](docs/THREAT_MODEL.md) and [approval API](docs/APPROVAL_API.md)
- [Phase 4 baseline](docs/PHASE_4_IMPLEMENTATION_REPORT.md)
- [Local development, migrations and full database tests](docs/LOCAL_DEVELOPMENT_SETUP.md)
- [Review architecture and policy](docs/HUMAN_IN_THE_LOOP.md), [state machine](docs/APPROVAL_STATE_MACHINE.md) and [recovery](docs/APPROVAL_RECOVERY.md)
- [Paired workflow evaluation](docs/AGENT_EVALUATION.md) and [feature matrix](docs/FEATURE_MATRIX.md)
- [Multi-agent execution](docs/MULTI_AGENT_ARCHITECTURE.md) and [conversation memory](docs/CONVERSATION_MEMORY.md)
- [Phase 3 report](docs/PHASE_3_IMPLEMENTATION_REPORT.md), [Phase 2 report](docs/PHASE_2_IMPLEMENTATION_REPORT.md) and [original audit](docs/CURRENT_SYSTEM_AUDIT.md)

## Attribution

Based on [Pragatheswar-72/support-agent](https://github.com/Pragatheswar-72/support-agent/tree/860a29ff80f6e9b866e4cf1098c042e0da425f24), MIT, copyright © 2026 Pragatheswar. See the unmodified [license](LICENSE). The [original demo screenshots](demo/) show the upstream UI before Phase 2. [TicketPilot](docs/TICKETPILOT_COMPARISON.md) informed the design review. Its source and fixtures have not been merged.
