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

test("polite agreement, changes of mind and confirmation are whole replies", () => {
  for (const reply of [
    "Yes, that sounds good!",
    "Sure, please proceed with the refund.",
    "OK, go ahead with it",
    "I confirm this refund",
    "yes please do",
    "Absolutely, please go ahead",
    "Sounds good to me",
    "Yep, let's do it!",
  ])
    expect(refundReply(reply)).toBe("yes");
  for (const reply of [
    "No, I’ve changed my mind.",
    "Nope, cancel it please",
    "Never mind",
    "Please cancel my refund request",
    "Don't proceed",
    "No, thank you!",
    "cancel it, thanks",
  ])
    expect(refundReply(reply)).toBe("no");
});

test("questions, hesitation and combined instructions cannot resolve the prompt", () => {
  for (const reply of [
    "Sure if it is free",
    "okay",
    "alright",
    "I confirm $3",
    "Please proceed?",
    "Okay, wait",
    "Yep, cancel it",
    "Wait, don't do that",
    "yes and no",
    "Never mind unless it's free",
    "No, please refund a different order",
    "yes please don't",
    "Maybe",
    "sounds good but not yet",
  ])
    expect(refundReply(reply)).toBe("unclear");
});
