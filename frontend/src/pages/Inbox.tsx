import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Archive, RefreshCw } from "lucide-react";
import { api, D, params, refresh, useData } from "../api";
import {
  Action,
  Badge,
  Data,
  Empty,
  Facts,
  Panel,
  time,
  Title,
} from "../ui/common";
import type { Ticket, User, Message } from "../types";
function Case({ ticket: t, user }: { ticket: Ticket; user: User }) {
  const q = useData<{
    customer: string;
    messages: Message[];
    payment: number | null;
    payment_status: string;
    approvals: string[];
  }>(D + "/inbox/" + t.ticket_id);
  const close = t.status === "open";
  return (
    <>
      <Panel
        title={"Ticket #" + t.ticket_id}
        action={<Badge value={t.status} />}
      >
        <h2>{t.subject}</h2>
        <small>Created {time(t.date)}</small>
        <Data q={q}>
          {(d) =>
            d.messages.length ? (
              d.messages.map((m, i) => (
                <div className="inset" key={i}>
                  <b>{m.role === "user" ? "Customer" : "ResolveAI"}</b>
                  <p>{m.text}</p>
                  <small>{time(m.date)}</small>
                </div>
              ))
            ) : (
              <p>No conversation is linked to this case.</p>
            )
          }
        </Data>
        {t.next_action && (
          <div className="inset">
            <h3>Next action</h3>
            <p>{t.next_action}</p>
          </div>
        )}
        {user.role !== "customer" && (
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
            <>
              <Facts
                values={{
                  Customer: d.customer,
                  Reference: "#" + t.customer,
                  Priority: <Badge value={t.priority} />,
                  Order: t.order_id && "#" + t.order_id,
                  Payment:
                    d.payment && "#" + d.payment + " · " + d.payment_status,
                  Updated: time(t.updated),
                }}
              />
              {d.approvals.map((id) => (
                <Link key={id} to={"/approvals?id=" + id}>
                  Review {id.slice(0, 8)}
                </Link>
              ))}
            </>
          )}
        </Data>
      </Panel>
    </>
  );
}
export default function Inbox({ user }: { user: User }) {
  const [url, change] = useSearchParams(),
    [status, set] = useState("all"),
    [offset, page] = useState(0),
    [search, filter] = useState("");
  const q = useData<Ticket[]>(
    D + "/inbox" + params({ status, offset, search }),
    20000,
  );
  return (
    <>
      <Title
        title="Support inbox"
        sub={
          user.role === "customer"
            ? "Your support requests"
            : "Review cases and follow up on escalations."
        }
      >
        <button onClick={() => refresh()}>
          <RefreshCw />
          Refresh
        </button>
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
              <option value="high">Escalated</option>
              <option value="closed">Resolved</option>
            </select>
          </div>
          <Data q={q}>
            {(rows) => (
              <div className="ticketList">
                {rows.map((t) => (
                  <button
                    className={
                      "case " +
                      (t.ticket_id ===
                      (Number(url.get("id")) || rows[0]?.ticket_id)
                        ? "selected"
                        : "")
                    }
                    key={t.ticket_id}
                    onClick={() => change({ id: String(t.ticket_id) })}
                  >
                    <span className="between">
                      <small>
                        #{t.ticket_id} · {time(t.date)}
                      </small>
                      <Badge value={t.status} />
                    </span>
                    <strong>{t.subject}</strong>
                    <small>
                      {t.order_id ? "Order #" + t.order_id : "General"} ·{" "}
                      {t.priority} priority
                    </small>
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
        {q.data?.length ? (
          <Case
            user={user}
            ticket={
              q.data.find((t) => t.ticket_id === Number(url.get("id"))) ||
              q.data[0]
            }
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
