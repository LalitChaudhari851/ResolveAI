# ResolveAI local progress

Phase 1 at 342d8cd was ahead of local main and supplied the base for Phase 2A. No merge or push. Test PostgreSQL uses Compose on 127.0.0.1 port 55432 with disposable schemas. SQLite tests and Playwright use isolated temporary databases.

| Revision | SQLite + PostgreSQL | TypeScript / lint / Vitest / build | Playwright |
|---|---|---|---|
| 342d8cd | 432 passed, 0 failures or skips, 344.07 s | Passed, 12 unit tests | CI baseline uses frontend unit checks |
| b214e56 · Phase 2A | 442 passed, 0 failures or skips, 585.36 s | Passed, 12 unit tests | 3 passed |
| 0e036b8 · Phase 2B | 452 passed, 0 failures or skips, 472.22 s | Passed, 12 unit tests | 4 passed |
| 788cc4f · Phase 3 | 462 passed, 0 failures or skips, 2042.639 s | Passed, 12 unit tests | 5 passed |
| 2a09638 · Phase 4 | 466 passed, 0 failures or skips, 1154.09 s | Passed, 12 unit tests | 5 passed |

The existing Starlette AnyIO deprecation and Zod annotation warnings are nonfatal. Local JUnit reports are ignored under .local. Never run migrations against dashboard.db during this work.

## Phase 2A

Ticket intake uses persistent owner-scoped keys. JPEG/PNG evidence is decoded and re-encoded into private ticket storage. Support and managers have ticket access, administrators retain identity duties only. Direct cancellation locks the owned order and payment and accepts only placed, unpaid orders. Administrator targets remain protected, including the last active administrator. Migration 0006 round-tripped on populated stores. The existing exact revision check was advanced to the new head.

## Phase 2B

Local signup and recovery require the configured demo tenant and a private terminal outbox. Verification and reset codes expire after 20 minutes and are single-use. Knowledge articles have tenant-scoped editorial versions for managers and administrators. Published articles are for human readers and remain separate from trusted AI policy sources. Migration 0007 round-tripped with existing data.

## Phase 3

Migration 0008 round-tripped on populated stores. The authenticated stream shares the original chat workflow, sends real stage updates and releases reply chunks after verification. Soft removal preserves financial recovery. Browser checks covered 390 and 768 pixel layouts and confirmed that notifications exclude private notes. The complete JUnit report in .local/phase3-788cc4f.xml confirmed the result after a terminal disconnect.

## Phase 4

The final run included 127 PostgreSQL cases. The populated migration test upgraded from 0005 to head, downgraded and upgraded again on both engines. Alembic reports a single head at 0008. Ruff and pip check passed. Each branch ends with a documentation commit recording the tested code revision above. No deployment, push or merge was performed.

The historical offline suite passed 45/45 in each execution mode. Multi-agent median latency was 185.56 ms and P95 was 364.82 ms. The 50 development and diagnostic cases passed offline after routing changes. Historical live scores remain unchanged in the archive.

| Independent evaluation | Accuracy | Median | P95 | Misses |
|---|---:|---:|---:|---|
| Offline | 12/16 (75%) | 93.76 ms | 213.93 ms | credit, change, unreceived, pair |
| Live local Ollama llama3.2:latest, supervised v3 | 13/16 (81.25%) | 694.28 ms | 33,759 ms | credit, transfer, unreceived |

TrustRAG is **not verified**. No isolated listener answered on port 8112 and no dedicated local key was configured. See [quality results and limitations](REMAINING_FAILURES.md) and [local setup](FRONTEND_SETUP.md). No held-out result was used for tuning.

## Manual verification

1. Start the isolated workspace, sign in as a customer and open a support ticket. Attach a synthetic damage image to a replacement request on order 1006. Verify that a different customer cannot download it.
2. Cancel unpaid order 1003. Check that paid order 1001 offers refund review. Approve its synthetic refund in a separate support session and inspect the receipt, alerts and absence of private notes in the customer session.
3. Verify signup and password recovery through the private terminal outbox. Test replay of a used code, administrative reset, deactivation and last-admin protection.
4. As a manager, upload a text article, publish it, save a revision and archive it. Check visibility as a customer after each operation.
5. At 390 and 768 pixels, navigate with the keyboard, stream a reply, rename a thread and remove it. Inspect the notification dialog with a screen reader and repeat under a slow connection.
