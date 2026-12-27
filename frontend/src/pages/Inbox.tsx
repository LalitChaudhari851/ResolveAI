import { NewRequest, Photo } from "./Requests";
import { useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import {
  AlertTriangle,
  Archive,
  Lock,
  MessageSquare,
  RefreshCw,
  Send,
} from "lucide-react";
import { api, D, params, randomId, refresh, useData } from "../api";
import {
  Action,
  Badge,
  Data,
  Empty,
  Facts,
  label,
  Panel,
  time,
  Title,
  toast,
} from "../ui/common";
import type {
  Message,
  StaffMember,
  Ticket,
  TicketMessage,
  User,
} from "../types";

type CaseData = {
  kind: string;
  has_photo: boolean;
  ticket: Ticket;
  customer: string;
  messages: Message[];
  replies: TicketMessage[];
  payment: number | null;
  payment_status: string | null;
  approvals: string[];
};

function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function CaseControls({
  ticket: t,
  staff,
}: {
  ticket: Ticket;
  staff: StaffMember[];
}) {
  const [priority, setPriority] = useState(t.priority);
  const [assignee, setAssignee] = useState(t.assignee_id || "");
  const [slaInput, setSlaInput] = useState(toLocalInput(t.sla_due_at));

  const save = useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      api<Ticket>("/v1/operations/tickets/" + t.ticket_id, payload, "PATCH"),
    onSuccess: (updated) => {
      setPriority(updated.priority);
      setAssignee(updated.assignee_id || "");
      setSlaInput(toLocalInput(updated.sla_due_at));
      toast("Ticket updated");
      void refresh();
    },
  });

  const slaChanged = slaInput !== toLocalInput(t.sla_due_at);
  const priorityChanged = priority !== t.priority;
  const assigneeChanged = (assignee || null) !== (t.assignee_id || null);

  return (
    <div className="stack ticketControls">
      <div className="inset stack">
        <label>
          Priority
          <select
            aria-label="Ticket priority"
            value={priority}
            disabled={save.isPending}
            onChange={(e) => setPriority(e.target.value as Ticket["priority"])}
          >
            <option value="normal">Normal (72h SLA)</option>
            <option value="high">High (24h SLA)</option>
            <option value="urgent">Urgent (4h SLA)</option>
          </select>
        </label>
        {priorityChanged && (
          <button
            disabled={save.isPending}
            onClick={() => save.mutate({ priority })}
          >
            Save priority
          </button>
        )}

        <label>
          Assignee
          <select
            aria-label="Ticket assignee"
            value={assignee}
            disabled={save.isPending}
            onChange={(e) => setAssignee(e.target.value)}
          >
            <option value="">Unassigned</option>
            {staff.map((m) => (
              <option key={m.id} value={m.id}>
                {m.email} ({label(m.role)})
              </option>
            ))}
          </select>
        </label>
        {assigneeChanged && (
          <button
            disabled={save.isPending}
            onClick={() => save.mutate({ assignee_id: assignee || null })}
          >
            Save assignee
          </button>
        )}

        <label>
          SLA due date {t.sla_manual ? "(manual)" : "(default)"}
          <input
            aria-label="SLA due date"
            type="datetime-local"
            value={slaInput}
            disabled={save.isPending}
            onChange={(e) => setSlaInput(e.target.value)}
          />
        </label>
        <div className="row wrap">
          {slaChanged && slaInput && (
            <button
              disabled={save.isPending}
              onClick={() =>
                save.mutate({ sla_due_at: new Date(slaInput).toISOString() })
              }
            >
              Save SLA
            </button>
          )}
          {t.sla_manual && (
            <button
              disabled={save.isPending}
              onClick={() => save.mutate({ sla_due_at: null })}
            >
              Reset SLA to default
            </button>
          )}
        </div>
        {save.isError && (
          <p role="alert" className="error">
            {save.error.message}
          </p>
        )}
      </div>
    </div>
  );
}

function ReplyComposer({
  ticket: t,
  isStaff,
}: {
  ticket: Ticket;
  isStaff: boolean;
}) {
  const [body, setBody] = useState("");
  const [visibility, setVisibility] = useState<"public" | "internal">("public");
  const attempt = useRef<{ payload: string; key: string } | null>(null);

  const send = useMutation({
    mutationFn: (payload: {
      body: string;
      visibility: "public" | "internal";
    }) => {
      const signature = JSON.stringify([t.ticket_id, payload]);
      if (attempt.current?.payload !== signature)
        attempt.current = { payload: signature, key: randomId() };
      return api<TicketMessage>(
        `/v1/tickets/${t.ticket_id}/messages`,
        payload,
        "POST",
        undefined,
        attempt.current.key,
      );
    },
    onSuccess: () => {
      attempt.current = null;
      setBody("");
      toast(visibility === "internal" ? "Internal note added" : "Reply sent");
      void refresh();
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    const trimmed = body.trim();
    if (!trimmed || send.isPending) return;
    send.mutate({ body: trimmed, visibility: isStaff ? visibility : "public" });
  }

  return (
    <form className="stack replyComposer" onSubmit={submit}>
      {isStaff && (
        <div
          className="row wrap visibilityToggle"
          role="group"
          aria-label="Message visibility"
        >
          <button
            type="button"
            className={visibility === "public" ? "selected" : ""}
            aria-pressed={visibility === "public"}
            onClick={() => setVisibility("public")}
          >
            <MessageSquare />
            Public reply
          </button>
          <button
            type="button"
            className={visibility === "internal" ? "selected internalBtn" : ""}
            aria-pressed={visibility === "internal"}
            onClick={() => setVisibility("internal")}
          >
            <Lock />
            Internal note (staff only)
          </button>
        </div>
      )}
      <label>
        {isStaff && visibility === "internal"
          ? "Internal note (hidden from customer)"
          : "Reply to ticket"}
        <textarea
          value={body}
          maxLength={4000}
          rows={3}
          disabled={send.isPending}
          placeholder={
            isStaff && visibility === "internal"
              ? "Add a private note for support staff…"
              : "Write a reply…"
          }
          onChange={(e) => setBody(e.target.value)}
        />
      </label>
      {!isStaff && t.status === "closed" && (
        <small>Sending a reply will reopen this resolved ticket.</small>
      )}
      {send.isError && (
        <p role="alert" className="error">
          {send.error.message}
        </p>
      )}
      <div className="row end">
        <button
          className="primary"
          type="submit"
          disabled={!body.trim() || send.isPending}
        >
          {isStaff && visibility === "internal" ? <Lock /> : <Send />}
          {send.isPending
            ? "Sending…"
            : isStaff && visibility === "internal"
              ? "Add internal note"
              : "Send reply"}
        </button>
      </div>
    </form>
  );
}

function Case({
  ticket: summary,
  user,
  staff,
}: {
  ticket: Ticket;
  user: User;
  staff: StaffMember[];
}) {
  const isStaff = user.role !== "customer";
  const q = useData<CaseData>(D + "/inbox/" + summary.ticket_id, 15000);
  const t = q.data?.ticket || summary;
  const close = t.status === "open";
  return (
    <>
      <Panel
        title={"Ticket #" + t.ticket_id}
        action={
          <div className="row wrap">
            <Badge value={t.priority} />
            {t.overdue && <Badge value="overdue" />}
            <Badge value={t.status} />
          </div>
        }
      >
        <h2>{t.subject}</h2>
        <small>
          Created {time(summary.date)} · Updated {time(summary.updated)}
        </small>
        <Data q={q}>
          {(d) => (
            <div className="stack">
              {d.has_photo && (
                <>
                  <strong>{label(d.kind)} · Synthetic request</strong>
                  <Photo id={t.ticket_id} />
                </>
              )}
              {d.messages.length > 0 && (
                <div className="stack">
                  <h4>Linked assistant conversation</h4>
                  {d.messages.map((m, i) => (
                    <div className="inset" key={"wf-" + i}>
                      <b>{m.role === "user" ? "Customer" : "ResolveAI"}</b>
                      <p>{m.text}</p>
                      <small>{time(m.date)}</small>
                    </div>
                  ))}
                </div>
              )}
              <div className="stack">
                <h4>{isStaff ? "Ticket thread" : "Replies"}</h4>
                {d.replies.length ? (
                  d.replies.map((m) => (
                    <div
                      className={
                        "inset ticketMsg " +
                        (m.visibility === "internal" ? "internalNote" : "")
                      }
                      key={m.id}
                    >
                      <div className="between">
                        <b className="row">
                          {m.visibility === "internal" && <Lock />}
                          {m.author_label}
                        </b>
                        {m.visibility === "internal" ? (
                          <span className="badge internal">Internal note</span>
                        ) : (
                          <small>{label(m.author_role)}</small>
                        )}
                      </div>
                      <p>{m.body}</p>
                      <small>{time(m.created_at)}</small>
                    </div>
                  ))
                ) : (
                  <p className="muted">No replies yet.</p>
                )}
              </div>
              <ReplyComposer ticket={t} isStaff={isStaff} />
            </div>
          )}
        </Data>
        {t.next_action && (
          <div className="inset">
            <h3>Next action</h3>
            <p>{t.next_action}</p>
          </div>
        )}
        {isStaff && (
          <Action
            name={close ? "Resolve ticket" : "Reopen ticket"}
            text={"Update ticket #" + t.ticket_id + "?"}
            run={() =>
              api(
                "/v1/operations/tickets/" + t.ticket_id,
                { status: close ? "closed" : "open" },
                "PATCH",
              )
            }
          />
        )}
      </Panel>
      <Panel title="Case details">
        <Data q={q}>
          {(d) => (
            <div className="stack">
              <Facts
                values={{
                  Customer: d.customer,
                  Reference: "#" + summary.customer,
                  Priority: <Badge value={t.priority} />,
                  ...(isStaff
                    ? { Assignee: t.assignee_email || "Unassigned" }
                    : {}),
                  "SLA due": t.sla_due_at ? (
                    <span className="row wrap">
                      {time(t.sla_due_at)}
                      {t.overdue && (
                        <AlertTriangle
                          size={14}
                          aria-label="Overdue"
                          className="error"
                        />
                      )}
                    </span>
                  ) : (
                    "—"
                  ),
                  "First response": t.first_response_at
                    ? time(t.first_response_at)
                    : "Pending",
                  Order: t.order_id && "#" + t.order_id,
                  Payment:
                    d.payment && "#" + d.payment + " · " + d.payment_status,
                  Updated: time(summary.updated),
                }}
              />
              {isStaff && (
                <CaseControls
                  key={`${t.ticket_id}-${t.priority}-${t.assignee_id || ""}-${t.sla_due_at || ""}-${t.sla_manual}`}
                  ticket={t}
                  staff={staff}
                />
              )}
              {d.approvals.map((id) => (
                <Link key={id} to={"/approvals?id=" + id}>
                  Review {id.slice(0, 8)}
                </Link>
              ))}
            </div>
          )}
        </Data>
      </Panel>
    </>
  );
}

export default function Inbox({ user }: { user: User }) {
  const isStaff = user.role !== "customer";
  const [url, change] = useSearchParams(),
    [status, set] = useState("all"),
    [assignee, setAssignee] = useState(""),
    [offset, page] = useState(0),
    [search, filter] = useState("");
  const q = useData<Ticket[]>(
    D +
      "/inbox" +
      params({
        status,
        offset,
        search,
        assignee: isStaff ? assignee : undefined,
      }),
    20000,
  );
  const staff = useData<StaffMember[]>(isStaff ? "/v1/operations/staff" : "");
  const active =
    q.data?.find((t) => t.ticket_id === Number(url.get("id"))) || q.data?.[0];
  return (
    <>
      <Title
        title="Support inbox"
        sub={
          isStaff
            ? "Review cases, assign ownership, track SLAs, and reply to customers."
            : "View your support tickets, read replies, and respond."
        }
      >
        <button onClick={() => refresh()}>
          <RefreshCw />
          Refresh
        </button>
        {!isStaff && (
          <NewRequest
            opened={(id) => {
              filter("");
              set("all");
              page(0);
              change({ id: String(id) });
            }}
          />
        )}
        {user.role === "support" && (
          <Link to="/approvals" className="button primary">
            Review refunds
          </Link>
        )}
      </Title>
      <div className="inbox">
        <section className="panel">
          <div className="row wrap filters">
            <input
              placeholder="Search tickets"
              aria-label="Search tickets"
              value={search}
              onChange={(e) => {
                filter(e.target.value);
                page(0);
              }}
            />
            <select
              aria-label="Ticket filter"
              value={status}
              onChange={(e) => {
                set(e.target.value);
                page(0);
              }}
            >
              <option value="all">All cases</option>
              <option value="open">Open</option>
              <option value="overdue">Overdue SLA</option>
              <option value="urgent">Urgent</option>
              <option value="high">High & urgent</option>
              {isStaff && <option value="unassigned">Unassigned</option>}
              <option value="closed">Resolved</option>
            </select>
            {isStaff && (
              <select
                aria-label="Assignee filter"
                value={assignee}
                onChange={(e) => {
                  setAssignee(e.target.value);
                  page(0);
                }}
              >
                <option value="">Any assignee</option>
                <option value="me">Assigned to me</option>
                {(staff.data || []).map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.email}
                  </option>
                ))}
              </select>
            )}
          </div>
          <Data q={q}>
            {(rows) => (
              <div className="ticketList">
                {rows.map((t) => (
                  <button
                    className={
                      "case " +
                      (t.ticket_id === active?.ticket_id ? "selected" : "")
                    }
                    key={t.ticket_id}
                    onClick={() => change({ id: String(t.ticket_id) })}
                  >
                    <span className="between">
                      <small>
                        #{t.ticket_id} · {time(t.date)}
                      </small>
                      <span className="row">
                        {t.overdue && <Badge value="overdue" />}
                        <Badge value={t.status} />
                      </span>
                    </span>
                    <strong>{t.subject}</strong>
                    <span className="between">
                      <small>
                        {t.order_id ? "Order #" + t.order_id : "General"} ·{" "}
                        {label(t.priority)}
                        {isStaff && t.assignee_email
                          ? " · " + t.assignee_email.split("@")[0]
                          : ""}
                      </small>
                      {!!t.message_count && (
                        <small>{t.message_count} msg</small>
                      )}
                    </span>
                  </button>
                ))}
                {!rows.length && <Empty>No tickets</Empty>}
                {offset > 0 && (
                  <button onClick={() => page(offset - 25)}>Previous</button>
                )}
                {rows.length === 25 && (
                  <button onClick={() => page(offset + 25)}>Next</button>
                )}
              </div>
            )}
          </Data>
        </section>
        {active ? (
          <Case
            key={active.ticket_id}
            user={user}
            ticket={active}
            staff={staff.data || []}
          />
        ) : (
          <div className="empty">
            <Archive />
            Select a support ticket to view its evidence
          </div>
        )}
      </div>
    </>
  );
}
