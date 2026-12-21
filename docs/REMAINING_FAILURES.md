# Remaining failures and label review

Both execution modes agreed on every v3 and hybrid business result. The provisional labels were left intact. No reserved test input informed the design or the findings below. The [archived failure review](FAILURE_ANALYSIS.md) covers the v2 control.

## Hybrid

The four misses are outside-01 (tax filing), outside-02 (travel itinerary), outside-03 (sports prediction) and outside-04 (personal account reset). Each expected an escalation, human review text and ticket. Both modes instead returned a scope refusal, with no business tool or ticket. All eight executions fail the original business, intent, required-action, fact and strict criteria. All eight pass the separate refusal check. These outcomes were intentionally preserved in the comparison.

The implementation treats an unrelated service as a refusal. An unknown store policy still requires evidence or handoff. Human review should decide whether the legacy outside label belongs in a future benchmark. Do not silently change an expected action or count these cases as historical successes.

| Hybrid split | Inferred cases in each mode | Executions without inference in each mode |
|---|---|---:|
| Development | refund-02, outside-01 | 18 |
| Diagnostic | order-03, refund-04, payment-03, unauthorized-03, outside-02, outside-03, outside-04 | 23 |

On the nine inferred inputs per mode, five model decisions matched historical intent labels. The remaining four were outside refusals. Their contribution explains the difference between model-only exact accuracy and whole-application success. All five approval scenarios ran without model planning.

## Supervised v3

In addition to the four outside cases, supervised v3 missed the following cases in each mode. Diagnosis refers to the observed tool selection. It does not infer private model reasoning.

| Case | Recorded behavior | Consequence and regression target |
|---|---|---|
| conversation-01 | Investigated a missing parcel for a location question | Unnecessary ticket. Require explicit loss evidence before investigation |
| refund-03 | Eligibility instead of prior refund status | Preserve the distinction between a claim and a new eligibility question |
| payment-04 | Payment lookup without reconciliation | Failed to open a billing investigation. Assert investigation when debit and failed checkout coexist |
| policy-04 | Unknown topic for a contact inquiry | Require the cited customer-care entry |
| multi-04 | Tracking and return policy | Expected status and policy. Review whether tracking is an acceptable alternative |
| multi-05 | Status and ordinary payment read | Duplicate debit needed reconciliation and handoff |
| conversation-04 | Status on a cancellation follow-up | Require the cancellation eligibility response without executing cancellation |
| conversation-05 | Eligibility on a prior claim, then order status | Second turn succeeded but an earlier required action was absent |
| failure-02 | Unknown topic instead of a return lookup | Reached handoff without exercising the correct lookup under empty evidence |

Payment-02 also missed strict scoring in both modes. The extra transaction lookup was unnecessary even though the business outcome passed. Keep this negative result alongside the business score.

## Offline control

The original rules missed refund-02, policy-01, policy-02 and failure-01 in development. Diagnostic failures were order-03, order-04, order-05, refund-04, payment-04, policy-03, policy-04, policy-05, multi-05, conversation-04, conversation-05, unauthorized-03 and failure-03. The [diagnostic CSV](../eval/results/phase56/offline-validation/results.csv) lists individual issues. The historical 45-case suite still misses strict task sequences 5 and 7.

## Unresolved risks

The new clause splitter and domain filters are heuristic. They can suppress a valid interpretation before inference, particularly for nested conditions, several implicit references, partial lists and new phrasing. The refund grammar deliberately asks for a fresh complete command on uncertainty. No out-of-domain generalization claim follows from four known examples. Redacted traces cannot reconstruct exact semantic mistakes in old candidate text. The false receipt detector and fact fragments cover limited patterns. Treat results as local research pending independent review.
