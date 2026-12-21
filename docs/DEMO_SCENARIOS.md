# Authenticated demonstration

## Phase 6 walkthrough

Use a fresh [Phase 6 store and two browser sessions](LOCAL_DEVELOPMENT_SETUP.md). Sign in as customer@resolve.test in workspace 1 and separately as support@resolve.test. For the following sequence use one customer conversation through step 3. Test step 4 in a fresh conversation. Complete the financial demonstration once per store.

1. Ask **What is your return policy?** Check the 30-day condition and return-t0-v2 in the explanation and trace.
2. Ask **My headphones arrived damaged. Can I return them?** Verify order 1001, 79.99 USD, an eligibility check and both return and inspection citations. No financial action occurs.
3. Ask **Where is my order and what happens if it arrives damaged?** Verify delivered status and damage guidance in one read wave. With no unambiguous recent order, supply 1001.
4. Ask **Refund my damaged order.** Supply **Refund order 1001 for damage** after clarification. Inspect the pending request, approve once in the support browser after checking evidence, then refresh the customer receipt. See the detailed review and audit steps below.
5. Ask **Show manager approval policy**. Expect unavailable and no internal section or thresholds.
6. Run the knowledge failure test below. It deliberately withholds TrustRAG configuration. Expect escalation without invented policy facts.
7. Run the interrupted process test below. It terminates only its private test worker, checks safe failure, verifies a new read on a new process and forces an RPC timeout. The checkpoint test separately interrupts the graph before joining, resumes after cleanup and verifies duplicate recovery.

```powershell
Set-Location -LiteralPath 'C:\Users\lalit\Desktop\Data Science\ResolveAI'
$py = '.\.venv\Scripts\python.exe'
& $py -m pytest -v tests/integration/test_protocol.py -m 'not postgres'
```

The test file covers all seven demonstrations using temporary databases and real MCP processes. For a live upstream smoke test, follow [the restricted local instructions](TRUSTRAG_INTEGRATION.md). The original approval demonstration below requires a separate fresh store.

## Approval-only walkthrough

Follow the [PowerShell startup guide](LOCAL_DEVELOPMENT_SETUP.md) using a fresh fixture store. Choose workspace 1. Use separate browser profiles or one ordinary and one private window at [the same URL](http://127.0.0.1:8501). The API stays running across the whole demonstration.

1. Sign in as `customer@resolve.test` with your chosen passphrase. Check Orders for 1001, delivered and paid.
2. In Customer chat enter **Refund order 1001**. Open Refund requests and note the request ID and 79.99 USD.
3. Confirm PENDING and no receipt. The request and waiting graph survive signing out and back in. A customer cannot approve it.
4. In the other window sign in as `support@resolve.test` or `manager@resolve.test`. Refresh Refund review and locate order 1001.
5. Compare payment, order, amount, current balance and risk. Enter a reason such as “Reviewed synthetic delivery evidence”. Choose Approve refund once.
6. The service records the reviewer and resumes the graph. It locks the records, checks authority, policy and current balance, then applies the simulated refund. If evidence changed, inspect the failure and submit a new request only after checking receipts.
7. Select Completed to verify the outcome, receipt ID and decision history. Replay or reconciliation must preserve that receipt.
8. In the customer window refresh Refund requests. Compare the completed amount and receipt ID. Open the earlier conversation to see the updated answer.
9. Sign out of the reviewer account. As `manager@resolve.test` open Operations audit. Compare the request ID, status sequence and refund ID. As `administrator@resolve.test` inspect Security events for approval.request, approval.approve and refund.settled. The administrator has no financial controls.
10. Use My account to inspect and revoke another active session or sign out everywhere. A revoked window returns to sign-in on its next request. Sign out of each remaining account.

For low-value confirmation use **Refund $10 for order 1006** on clean fixtures. The owner must confirm the displayed amount. For a denial, use a fresh pending standard request and enter a rejection reason. The $150 multi-part test uses a dedicated temporary payment in `tests/integration/test_authenticated_refunds.py`. The regular demo does not depend on that test fixture.
