// Match the entire reply. A substring, question or condition cannot authorize a refund.
const confirmReplies = new Set([
  "yes",
  "yes please",
  "yes please do",
  "yes go ahead",
  "yes please go ahead",
  "go ahead",
  "please go ahead",
  "go ahead please",
  "confirm it",
  "confirm the refund",
  "please confirm the refund",
]);

const cancelReplies = new Set([
  "no",
  "no thanks",
  "no thank you",
  "no please cancel",
  "no cancel it",
  "cancel it",
  "cancel it please",
  "please cancel it",
  "cancel the refund",
  "cancel this refund",
  "please cancel the refund",
]);

export function refundReply(text: string) {
  const phrase = text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/^(yes|no|please|go ahead|cancel it), */, "$1 ")
    .replace(/(?:\.|!+)$/, "")
    .trim();
  if (confirmReplies.has(phrase)) return "yes";
  if (cancelReplies.has(phrase)) return "no";
  if (
    /^(?:yes|no|(?:please )?(?:go ahead|(?:confirm|cancel) (?:it|(?:this|the) refund)))\b/.test(
      phrase,
    )
  )
    return "unclear";
  return undefined;
}
