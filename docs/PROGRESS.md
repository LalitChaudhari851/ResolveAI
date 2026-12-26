# ResolveAI local progress

Phase 1 at 342d8cd was ahead of local main and supplied the base for Phase 2A. No merge or push. Test PostgreSQL uses Compose on 127.0.0.1 port 55432 with disposable schemas. SQLite tests and Playwright use isolated temporary databases.

| Revision | SQLite + PostgreSQL | TypeScript / lint / Vitest / build | Playwright |
|---|---|---|---|
| 342d8cd | 432 passed, 0 failures or skips, 344.07 s | Passed, 12 unit tests | CI baseline uses frontend unit checks |
| b214e56 · Phase 2A | 442 passed, 0 failures or skips, 585.36 s | Passed, 12 unit tests | 3 passed |
| 0e036b8 · Phase 2B | 452 passed, 0 failures or skips, 472.22 s | Passed, 12 unit tests | 4 passed |
| 788cc4f · Phase 3 | 462 passed, 0 failures or skips, 2042.639 s | Passed, 12 unit tests | 5 passed |

The existing Starlette AnyIO deprecation and Zod annotation warnings are nonfatal. Local JUnit reports are ignored under .local. Never run migrations against dashboard.db during this work.

## Phase 2A

Ticket intake uses persistent owner-scoped keys. JPEG/PNG evidence is decoded and re-encoded into private ticket storage. Support and managers have ticket access, administrators retain identity duties only. Direct cancellation locks the owned order and payment and accepts only placed, unpaid orders. Administrator targets remain protected, including the last active administrator. Migration 0006 round-tripped on populated stores. The existing exact revision check was advanced to the new head.

## Phase 2B

Local signup and recovery require the configured demo tenant and a private terminal outbox. Verification and reset codes expire after 20 minutes and are single-use. Knowledge articles have tenant-scoped editorial versions for managers and administrators. Published articles are for human readers and remain separate from trusted AI policy sources. Migration 0007 round-tripped with existing data.

## Phase 3

Migration 0008 round-tripped on populated stores. The authenticated stream shares the original chat workflow, sends real stage updates and releases reply chunks after verification. Soft removal preserves financial recovery. Browser checks covered 390 and 768 pixel layouts and confirmed that notifications exclude private notes. The complete JUnit report in .local/phase3-788cc4f.xml confirmed the result after a terminal disconnect.
