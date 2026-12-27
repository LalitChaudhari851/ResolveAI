import { expect, test } from "vitest";
import { refundReply } from "./refundReply";

test("recognizes standalone polite refund replies", () => {
  for (const text of [
    "yes",
    "Yes, please!",
    "GO  AHEAD",
    "please go ahead.",
    "Yes, go ahead",
  ])
    expect(refundReply(text)).toBe("yes");
  for (const text of [
    "no",
    "No, thanks!",
    "no thank you",
    "cancel it",
    "Cancel it, please.",
  ])
    expect(refundReply(text)).toBe("no");
});

test("mixed, conditional and questioning replies never authorize an action", () => {
  for (const text of [
    "yes please, but only $5",
    "go ahead if eligible",
    "go ahead?",
    "no thanks, go ahead",
    "cancel it unless I get free shipping",
    "yes no",
    "no, yes please",
    "yes please\ncancel it",
  ])
    expect(refundReply(text)).toBe("unclear");
});

test("ordinary questions and negations remain chat messages", () => {
  for (const text of [
    "Where is order 1001?",
    "Can I cancel it?",
    "don't go ahead",
    "do not cancel it",
    "cancel order 1003",
  ])
    expect(refundReply(text)).toBeUndefined();
});
