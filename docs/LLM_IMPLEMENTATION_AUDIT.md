# ResolveAI inference audit at Phase 5

The application calls `api.chat → runtime.turn → runtime._execute → src/orchestrator.py:run_orchestrator`. When current_runner is set, this returns the durable graph result directly. The older `route_node` and `src/agents/base.py:run_tool_agent` perform real LangChain invocation when called directly with configured providers. The presence of those prompts and the Groq/Gemini pool in `src/llm.py:get_llm` does not establish that the application used them. Legacy agent modules bind tools, and `src/tools.py:escalate_to_human` simulates a ticket. The durable graph writes actual synthetic ticket rows.

All workflow references below are relative to `src/workflows`. Categories describe the original default, with the optional live path identified separately.

| Capability | Classification before 5.5 | Evidence |
|---|---|---|
| Intent | Rule-based with optional hybrid fallback | planner.rules checks regexes and substrings, supervisor labels intents with tool names. planner.supervise consults providers.plan_reads only after no match or force_model |
| Multiple intents | Rule-based | planner.rules splits clauses, returns early for disputes and cancellation combinations |
| Decomposition | Rule-based | planner.rules adds dependencies. types.Proposed originally included only read choices, no dependencies |
| Routing | Deterministic | graph.Runner.route and dispatch use a static graph, ready sets and write gates |
| Specialist selection | Deterministic | types.AGENTS maps tool to domain, single goes to generalist |
| Tools and arguments | Hybrid, live quality unverified | planner.ID, topic, item_reference and rules. Optional ChatProvider.complete submits a plan_reads schema and accepts function arguments or content |
| Conversation references | Deterministic | storage.Run.initial supplies last_order and pending tasks to planner.rules. The old provider received just the current text |
| Order, refund and payment work | Deterministic | specialists.read_task and mutate use scoped repositories and services. The named nodes all call Runner.worker |
| Knowledge | Deterministic | specialists.LocalPolicy.lookup selects entries in src/tools.py:_FAQ. Missing evidence abstains |
| Customer response | Deterministic, LLM authoring missing | verification.statement templates, Runner.review, escalate and human_review. No application model rewrite |
| Verification | Deterministic | verification.verify checks task binding, evidence and receipt fields. Its optional exact-text comparison was unused by normal rendering |
| Escalation | Rule-based and mocked planning | Runner.review flags incomplete work, specialists.ticket commits a case. providers.MockProvider defaults to an escalation JSON choice |
| Refund eligibility | Deterministic | src/services/refund_service.py:_balance and eligibility |
| Authority | Deterministic | src/services/security.py:check_tool, check_owner and live_actor, approval_policy.authorize |
| Money | Deterministic synthetic transactions | src/services/approvals.py:revalidate_approval, settle and receipt, refund_service.apply_locked |
| Live behavior | Implemented but unverified in Phase 5 | providers.ChatProvider.complete supported HTTPX and tool schemas. Provider failures could become escalations. Missing partial usage fields were converted to zero |

## Baseline interpretation

Both modes shared decision code, tools, evidence and templates. Single runs one ready task at a time. Multi dispatches concurrent independent reads through named graph nodes. Existing handoff counts are changes in successive task labels. They do not count independent model conversations.

All 45 historical scenarios can pass their business checks with zero inference. `eval/workflows.py:evaluate` supplies MockProvider, `eval/approval_scenarios.py:experiment` supplies fixture actors and a scripted provider. The earlier live flag forces read planning, skips some cases and omits the approval experiments. `eval/run_eval.py --dry-run` validates 21 labels only. A simulated model timeout or mocked function response is never real inference evidence. The strict misses at 5 and 7 remain in the original oracle.

The Phase 1 catalog in `docs/TESTING_STRATEGY.md` spans 200 draft cases. It mixes chat text with restart, staff, worker, payment and notification instructions. Some expectations assume unavailable policy data, pre-approval behavior or unsupported tooling. The new catalog separates injected events from customer text, uses current ownership and policy rules and leaves unimplemented infrastructure outside language scoring. Historical labels and results remain intact.
