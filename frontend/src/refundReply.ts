// Only a complete, unqualified answer may resolve the current prompt.
// The server still authorizes the action against its approval ID and version.
const positive = "(?:yes|yep|yeah|sure|absolutely|definitely)";
const acknowledgement = "(?:ok(?:ay)?|alright)";
const proceed = "(?:go ahead|proceed)(?: with (?:it|(?:the|this|my) refund))?";
const confirm = "(?:i (?:do )?)?confirm(?: it| (?:the|this|my) refund)?";
const agreement =
  "(?:that sounds good|sounds good(?: to me)?|that works for me|let's do it|go for it|please do)";
const negative = "(?:no|nope|nah)";
const cancel =
  "(?:cancel|stop)(?: it| (?:the|this|my) (?:refund(?: request)?|request))";
const declined =
  "(?:i(?:'ve| have)? changed my mind|never ?mind|(?:do not|don't) (?:proceed|do it)|i don't want (?:it|the refund))";
const politeness = "(?: (?:please|thanks|thank you))?";
const yesReply = new RegExp(
  "^(?:" +
    positive +
    "|(?:(?:" +
    positive +
    "|" +
    acknowledgement +
    ") )?(?:please )?(?:" +
    [proceed, confirm, agreement].join("|") +
    "))" +
    politeness +
    "$",
);
const noReply = new RegExp(
  "^(?:" +
    negative +
    "|(?:" +
    negative +
    " )?(?:please )?(?:" +
    cancel +
    "|cancel|" +
    declined +
    "))" +
    politeness +
    "$",
);
const ambiguous = new RegExp(
  "^(?:please )?(?:" +
    [
      positive,
      acknowledgement,
      negative,
      proceed,
      confirm,
      agreement,
      cancel,
      declined,
      "cancel",
      "wait",
      "hold on",
      "maybe",
      "do it",
    ].join("|") +
    ")\\b",
);

export function refundReply(text: string) {
  const phrase = text
    .trim()
    .toLowerCase()
    .replace(/’/g, "'")
    .replace(/\s+/g, " ")
    .replace(/, */g, " ")
    .replace(/(?:\.|!+)$/, "")
    .trim();
  if (yesReply.test(phrase)) return "yes";
  if (noReply.test(phrase)) return "no";
  // An order cancellation is a separate request, even on a refund thread.
  if (/^(?:please )?cancel (?:my |the )?order\b/.test(phrase)) return undefined;
  if (ambiguous.test(phrase)) return "unclear";
  return undefined;
}
