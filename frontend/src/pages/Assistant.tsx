import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useIsMutating, useMutation } from "@tanstack/react-query";
import Markdown from "react-markdown";
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  Check,
  Clock3,
  Copy,
  History,
  MessageCircle,
  Package,
  PanelRight,
  Plus,
  Pencil,
  Search,
  Undo2,
  X,
} from "lucide-react";
import { api, cache, D, params, randomId, refresh, useData } from "../api";
import { refundReply } from "../refundReply";
import type { Message, Review, Thread } from "../types";
import {
  Badge,
  Modal,
  Data,
  Empty,
  label,
  money,
  time,
  toast,
} from "../ui/common";
const topics = [
  "Where is my order 1001?",
  "Can I return order 1001?",
  "What is your return policy?",
];
import { Timeline } from "../ui/Timeline";
const approvalPath = (id: string) => "/v1/approvals/" + encodeURIComponent(id);

type RefundActionProps = { id: string } & (
  { workflow: string; recovery?: false } | { recovery: true; workflow?: never }
);
function RefundActions({ id, workflow, recovery }: RefundActionProps) {
  const path = approvalPath(id);
  const busy = useIsMutating({ mutationKey: [path] }) > 0;
  const review = useData<Review>(path, 10000);
  const decision = useMutation({
    mutationKey: [path],
    mutationFn: ({
      action,
      version,
    }: {
      action: "confirm" | "cancel";
      version: number;
    }) =>
      api<Review>(path + "/" + action, {
        version,
        reason:
          action === "confirm"
            ? "Customer confirmed the refund in chat."
            : "Customer cancelled the refund request in chat.",
      }),
    onSuccess: (result) => {
      cache.setQueryData([path], result);
      toast("Refund · " + label(result.status));
    },
    onSettled: () => refresh(),
  });

  // Decisions are bound to an authenticated approval, never to the text of a reply.
  const a = review.data;
  if (
    review.isError ||
    (a && ((!recovery && a.workflow_id !== workflow) || a.id !== id))
  )
    return (
      <div role="alert" className="row wrap error">
        Unable to verify this request.
        <button onClick={() => void review.refetch()}>Retry</button>
      </div>
    );
  if (!a)
    return (
      <p role="status" className="muted">
        Checking refund status…
      </p>
    );
  if (!recovery && (a.status !== "PENDING" || !a.can_decide))
    return <p role="status">{a.outcome}</p>;
  const amount = money(a.amount, a.currency);
  const confirm =
    !recovery && a.level === "customer" && a.actions.includes("confirm");
  const cancel =
    a.status === "PENDING" && a.can_decide && a.actions.includes("cancel");
  if (!recovery && !confirm && !cancel) return null;
  return (
    <div
      className={recovery ? "refundActions refundRecovery" : "refundActions"}
      role="group"
      aria-label={
        (recovery ? "Original refund for order #" : "Refund for order #") +
        a.order_id
      }
    >
      {recovery && (
        <>
          <div className="row wrap">
            <strong>
              Original request · Order #{a.order_id} · {amount}
            </strong>
            <Badge value={a.status} />
          </div>
          {a.status === "PENDING" && (
            <p>
              Review or cancel the original request before starting another.
              Replying “yes” here won’t confirm it.
            </p>
          )}
        </>
      )}
      <div className="row wrap">
        {recovery && (
          <Link
            className="button"
            to={"/approvals?id=" + encodeURIComponent(id)}
          >
            View original request
          </Link>
        )}
        {confirm && (
          <button
            className="primary"
            disabled={!a.eligible || busy}
            onClick={() =>
              decision.mutate({ action: "confirm", version: a.version })
            }
          >
            <Check aria-hidden="true" />
            {decision.isPending && decision.variables.action === "confirm"
              ? "Confirming…"
              : "Confirm " + amount + " refund"}
          </button>
        )}
        {cancel && (
          <button
            className="danger"
            disabled={busy}
            onClick={() =>
              decision.mutate({ action: "cancel", version: a.version })
            }
          >
            <X aria-hidden="true" />
            {decision.isPending && decision.variables.action === "cancel"
              ? "Cancelling…"
              : recovery
                ? "Cancel original request"
                : "Cancel refund"}
          </button>
        )}
      </div>
      {confirm && !a.eligible && (
        <small>This refund is no longer eligible.</small>
      )}
      {decision.isError && (
        <p role="alert" className="error">
          {decision.error.message}
        </p>
      )}
    </div>
  );
}

function Exchange({ m }: { m: Message }) {
  const bot = m.role === "assistant";
  const payment = m.steps.some((s) => s.tool === "payment");
  return (
    <article className={bot ? "bot" : "human"}>
      {bot && <img src="/resolve.svg" width="29" height="29" alt="" />}
      <div>
        <div className="row byline">
          <b>{bot ? "ResolveAI" : "You"}</b>
          <small>{time(m.date)}</small>
        </div>
        <div className="bubble">
          {bot ? (
            <Markdown
              allowedElements={[
                "p",
                "strong",
                "em",
                "li",
                "ol",
                "ul",
                "code",
                "pre",
                "blockquote",
                "br",
              ]}
              unwrapDisallowed
            >
              {m.text}
            </Markdown>
          ) : (
            m.text
          )}
        </div>
        {bot && m.approval && m.status === "waiting" && (
          <RefundActions
            key={m.approval}
            id={m.approval}
            workflow={m.workflow}
          />
        )}
        {bot && m.recovery_id && !m.approval && (
          <RefundActions id={m.recovery_id} recovery />
        )}
        {bot && (
          <div className="row wrap links">
            {m.order && (
              <Link
                className="button"
                to={(payment ? "/payments" : "/orders") + "?id=" + m.order}
              >
                <Package />
                {payment ? "Payment" : "Order"} #{m.order}
              </Link>
            )}
            {m.approval && (
              <Link className="button" to={"/approvals?id=" + m.approval}>
                <Undo2 />
                {m.status === "completed"
                  ? "View receipt"
                  : "View request"}{" "}
                <Badge value={m.approval_status || m.status} />
              </Link>
            )}
            {m.steps
              .flatMap((s) => s.sources)
              .map((c, i) => (
                <Link className="button" key={i} to={"/knowledge?q=" + c.id}>
                  <BookOpen />
                  {c.title}
                </Link>
              ))}
            <button
              className="icon"
              aria-label="Copy response"
              onClick={() =>
                navigator.clipboard
                  .writeText(m.text)
                  .then(() => toast("Response copied"))
                  .catch(() => toast("Copy unavailable"))
              }
            >
              <Copy />
            </button>
          </div>
        )}
      </div>
    </article>
  );
}
export default function Assistant() {
  const [url, update] = useSearchParams(),
    sid = url.get("id") || "";
  const [search, filter] = useState(""),
    [draft, set] = useState(url.get("ask") || ""),
    [pane, toggle] = useState(""),
    [skip, page] = useState(0),
    [more, older] = useState(0);
  const threads = useData<Thread[]>(
    D + "/threads" + params({ search, offset: skip }),
  );
  const messages = useData<Message[]>(
    sid
      ? D + "/threads/" + encodeURIComponent(sid) + params({ offset: more })
      : "",
    10000,
  );
  const last = messages.data?.filter((m) => m.role === "assistant").at(-1);
  // Never infer a decision from message text, an older page or another thread.
  const latest = more === 0 ? messages.data?.at(-1) : undefined;
  const target =
    latest?.role === "assistant" && latest.status === "waiting"
      ? latest.approval
      : undefined;
  const path = target ? approvalPath(target) : "";
  const review = useData<Review>(path);
  const a = review.data;
  const prompt =
    !messages.isError &&
    !review.isError &&
    a &&
    a.id === target &&
    a.workflow_id === latest?.workflow &&
    a.can_decide &&
    a.status === "PENDING"
      ? a
      : undefined;
  const canConfirm =
    prompt?.level === "customer" &&
    prompt.eligible &&
    prompt.actions.includes("confirm");
  const canCancel = prompt?.actions.includes("cancel");
  const draftTarget = useRef<string | undefined>(undefined);
  const draftWorkflow = useRef<string | undefined>(undefined);
  const deciding = useIsMutating({ mutationKey: [path] }) > 0;
  const answer = useMutation({
    mutationKey: [path],
    mutationFn: (body: {
      session_id: string;
      version: number;
      answer: "yes" | "no";
    }) => api<Review>(path + "/reply", body),
    onSuccess: (result) => {
      cache.setQueryData([approvalPath(result.id)], result);
      set("");
      toast("Refund · " + label(result.status));
    },
    onError: (error) => toast(error.message),
    onSettled: () => refresh(),
  });
  const box = useRef<HTMLDivElement>(null),
    input = useRef<HTMLTextAreaElement>(null);
  const [progress, status] = useState("");
  const [partial, stream] = useState("");
  const [editing, edit] = useState(false);
  const [title, rename] = useState("");
  const manage = useMutation({
    mutationFn: (remove: boolean) =>
      api(
        D + "/threads/" + encodeURIComponent(sid),
        remove ? undefined : { title },
        remove ? "DELETE" : "PATCH",
      ),
    onSuccess: (_, remove) => {
      edit(false);
      if (remove) {
        choose();
        cache.removeQueries({
          predicate: (q) => String(q.queryKey[0]).startsWith(D + "/threads/"),
        });
      }
      filter("");
      page(0);
      void refresh();
      toast(remove ? "Conversation removed" : "Conversation renamed");
    },
  });
  const turn = useMutation({
    onMutate: () => {
      stream("");
      status("Starting…");
    },
    mutationFn: (body: {
      message: string;
      request_id: string;
      session_id?: string;
      reply_to?: string;
    }) =>
      api<{ session_id: string }>(
        "/chat/stream",
        body,
        "POST",
        undefined,
        undefined,
        (frame) => {
          if (frame.stage)
            status(
              (
                {
                  accepted: "Request received…",
                  supervisor: "Planning next steps…",
                  dispatch: "Checking records…",
                  review: "Checking the response…",
                } as Record<string, string>
              )[frame.stage] || "Working…",
            );
          if (frame.delta) stream((text) => text + frame.delta);
        },
      ),
    onSuccess: (r) => {
      set("");
      older(0);
      update({ id: r.session_id });
      return refresh();
    },
  });
  const scroll = () => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  };
  useEffect(() => {
    scroll();
  }, [last?.id, turn.isPending, sid, more, partial]);
  function choose(id?: string) {
    if (turn.isPending || answer.isPending) return;
    turn.reset();
    draftWorkflow.current = undefined;
    draftTarget.current = undefined;
    update(id ? { id } : {});
    set("");
    older(0);
    toggle("");
    input.current?.focus();
  }
  function send() {
    if (!draft.trim() || turn.isPending || deciding || answer.isPending) return;
    const typed = draft.trim();
    const word = refundReply(typed);
    const discardDraft =
      word === "no" && latest?.status === "clarify" && !target;
    const text = discardDraft ? "cancel it" : typed;
    if (word === "yes" || (word === "no" && !discardDraft)) {
      if (!prompt || draftTarget.current !== prompt.id) {
        toast(
          "No current refund prompt for this reply. Check the latest request.",
        );
        return;
      }
      if (word === "yes" ? !canConfirm : !canCancel) {
        toast(
          "This action is unavailable. Check the refund review requirements.",
        );
        return;
      }
      answer.mutate({ session_id: sid, version: prompt.version, answer: word });
      return;
    }
    if (prompt && word === "unclear") {
      toast(
        canConfirm
          ? "No action taken. Reply “yes please” to confirm or “no thanks” to cancel."
          : "No action taken. Reply “cancel it” to cancel the pending request.",
      );
      return;
    }
    turn.mutate(
      turn.variables?.message === text &&
        turn.variables.session_id === (sid || undefined) &&
        turn.variables.reply_to === draftWorkflow.current &&
        turn.isError
        ? turn.variables
        : {
            message: text,
            request_id: randomId(),
            session_id: sid || undefined,
            reply_to: sid ? draftWorkflow.current : undefined,
          },
    );
  }
  return (
    <section className={"chat panel " + pane}>
      <div className="chatLeft stack">
        <button
          className="primary"
          disabled={turn.isPending}
          onClick={() => choose()}
        >
          <Plus />
          New conversation
        </button>
        <div className="inputline">
          <Search />
          <input
            placeholder="Search conversations"
            value={search}
            onChange={(e) => {
              filter(e.target.value);
              page(0);
            }}
          />
        </div>
        <h4>Conversations</h4>
        <Data q={threads}>
          {(list) =>
            list.length ? (
              list.map((t) => (
                <button
                  className={"chatlink " + (t.id === sid ? "selected" : "")}
                  key={t.id}
                  disabled={turn.isPending}
                  onClick={() => choose(t.id)}
                >
                  <MessageCircle />
                  <span>
                    {t.title}
                    <small>{time(t.date)}</small>
                  </span>
                </button>
              ))
            ) : (
              <Empty>No conversations yet</Empty>
            )
          }
        </Data>
        <div className="row">
          {skip > 0 && <button onClick={() => page(skip - 30)}>Newer</button>}
          {threads.data?.length === 30 && (
            <button onClick={() => page(skip + 30)}>Older</button>
          )}
        </div>
      </div>
      <div className="chatMain">
        <div className="between chatHead">
          <button
            className="icon history"
            aria-label="Conversation history"
            onClick={() => toggle(pane === "left" ? "" : "left")}
          >
            <History />
          </button>
          <h2>AI Assistant</h2>
          {sid && messages.data && (
            <button
              className="icon"
              aria-label="Manage conversation"
              disabled={turn.isPending}
              onClick={() => {
                manage.reset();
                rename(threads.data?.find((t) => t.id === sid)?.title || "");
                edit(true);
              }}
            >
              <Pencil />
            </button>
          )}
          {editing && (
            <Modal
              title="Manage conversation"
              close={() => {
                if (!manage.isPending) edit(false);
              }}
            >
              <form
                className="stack"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (title.trim()) manage.mutate(false);
                }}
              >
                <label>
                  Conversation name
                  <input
                    required
                    maxLength={90}
                    value={title}
                    onChange={(e) => rename(e.target.value)}
                  />
                </label>
                <button
                  className="primary"
                  disabled={!title.trim() || manage.isPending}
                >
                  Save name
                </button>
                <p>
                  Removing this conversation hides it from history. Pending
                  reviews continue and receipts stay available.
                </p>
                <button
                  className="danger"
                  type="button"
                  disabled={manage.isPending}
                  onClick={() => {
                    if (
                      window.confirm("Remove this conversation from history?")
                    )
                      manage.mutate(true);
                  }}
                >
                  Remove conversation
                </button>
                {manage.isError && <p role="alert">{manage.error.message}</p>}
              </form>
            </Modal>
          )}
          <button
            title="Execution details"
            className="icon"
            onClick={() => toggle(pane === "right" ? "" : "right")}
          >
            <PanelRight />
          </button>
        </div>
        <div ref={box} className="messages">
          {sid ? (
            <Data q={messages}>
              {(list) => (
                <>
                  {list.length === 40 && (
                    <button onClick={() => older(more + 40)}>
                      Earlier messages
                    </button>
                  )}
                  {list.map((m) => (
                    <Exchange key={m.id} m={m} />
                  ))}
                  {more > 0 && (
                    <button onClick={() => older(more - 40)}>
                      Newer messages
                    </button>
                  )}
                </>
              )}
            </Data>
          ) : (
            !turn.isPending && (
              <div className="welcome">
                <img width="48" height="48" src="/resolve.svg" alt="" />
                <h1>How can I help?</h1>
                <p>Ask about an order, payment or store policy.</p>
                {topics.map((t) => (
                  <button
                    key={t}
                    onClick={() => {
                      set(t);
                      input.current?.focus();
                    }}
                  >
                    {t}
                  </button>
                ))}
              </div>
            )
          )}
          {turn.isPending && (
            <>
              <article className="human">
                <div className="bubble">{turn.variables.message}</div>
              </article>
              <p role="status" className="row muted">
                <Clock3 />
                {partial || progress}
              </p>
            </>
          )}
          {turn.isError && (
            <div role="alert" className="error">
              {turn.error.message}{" "}
              <button onClick={() => turn.mutate(turn.variables)}>Retry</button>
            </div>
          )}
        </div>
        <div className="composer">
          {prompt && (canConfirm || canCancel) && (
            <div className="refundHint" role="status">
              Order #{prompt.order_id} · {money(prompt.amount, prompt.currency)}{" "}
              refund ·{" "}
              {canConfirm && (
                <>
                  Reply <b>yes</b> to confirm
                </>
              )}
              {canCancel && (
                <>
                  {canConfirm ? " or " : "Reply "}
                  <b>no</b> to cancel
                </>
              )}
            </div>
          )}
          <div className="row">
            {sid && (
              <>
                <button onClick={() => set("Can I return it?")}>
                  Can I return it?
                </button>
                <button
                  className="icon"
                  aria-label="Scroll to bottom"
                  onClick={scroll}
                >
                  <ArrowDown />
                </button>
              </>
            )}
          </div>
          <div className="inputline">
            <textarea
              aria-label="Message"
              ref={input}
              value={draft}
              maxLength={4000}
              disabled={turn.isPending || answer.isPending}
              rows={2}
              placeholder={
                canConfirm && canCancel
                  ? "Try “go ahead” or “no thanks”…"
                  : canCancel
                    ? "Type “cancel it” to cancel…"
                    : "Message ResolveAI…"
              }
              onChange={(e) => {
                if (!draft.trim()) {
                  draftTarget.current = target;
                  draftWorkflow.current = latest?.workflow;
                }
                set(e.target.value);
              }}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  send();
                }
              }}
            />
            <button
              className="primary"
              aria-label="Send message"
              disabled={
                !draft.trim() || turn.isPending || deciding || answer.isPending
              }
              onClick={send}
            >
              <ArrowUp />
            </button>
          </div>
          <small>
            Shift + Enter for a new line · Never share passwords or card
            numbers.
          </small>
        </div>
      </div>
      <div className="chatRight stack">
        <div className="between">
          <h2>Execution details</h2>
          <button
            className="icon"
            aria-label="Close details"
            onClick={() => toggle("")}
          >
            <X />
          </button>
        </div>
        {last ? (
          <>
            <Badge value={last.status} />
            <small>Workflow · {last.workflow.slice(0, 12)}</small>
            <p>
              {Math.round(last.duration || 0)} ms{" "}
              {last.tokens != null && " · " + last.tokens + " tokens"}
            </p>
            <Timeline simple steps={last.steps} />
          </>
        ) : (
          <Empty>Verified steps appear after a response.</Empty>
        )}
      </div>
    </section>
  );
}
