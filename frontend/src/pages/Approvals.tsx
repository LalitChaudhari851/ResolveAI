import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  CheckCircle2,
  Clock,
  RefreshCw,
  SlidersHorizontal,
} from "lucide-react";
import { api, params, refresh, useData } from "../api";
import type { Audit, Page, Review, User } from "../types";
import {
  Action,
  Badge,
  Data,
  date,
  Empty,
  Facts,
  label,
  Modal,
  money,
  Pager,
  Panel,
  time,
  Title,
} from "../ui/common";
const base = "/v1/approvals";
function ReviewDetail({ id }: { id: string }) {
  const path = base + "/" + encodeURIComponent(id);
  const q = useData<Review>(path, 6000),
    history = useData<Audit[]>(path + "/history", 6000);
  const [reason, note] = useState("");
  return (
    <Data q={q}>
      {(a) => (
        <>
          <div className="between">
            <div>
              <h1>{money(a.amount, a.currency)}</h1>
              <p>
                Order #{a.order_id} · Customer #{a.customer_id}
              </p>
            </div>
            <Badge value={a.status} />
          </div>
          {a.refund_id && a.status === "COMPLETED" && (
            <div className="receipt">
              <CheckCircle2 />
              Receipt #{a.refund_id} · {money(a.amount, a.currency)} ·{" "}
              {time(a.executed_at || "")}
            </div>
          )}
          <div className="inset">
            <h3>{a.products.join(", ")}</h3>
            <p>{a.reason}</p>
          </div>
          <Facts
            values={{
              "Approval ID": <code>{id}</code>,
              "Required review": label(a.level),
              Risk: <Badge value={a.risk} />,
              Order: label(a.order_status),
              Payment: "#" + a.payment_id + " · " + label(a.payment_status),
              "Eligible for amount": a.eligible ? "Yes" : "No",
              "Remaining balance": money(a.current_balance, a.currency),
              "Cumulative exposure": money(a.exposure, a.currency),
              Expires: time(a.expires_at),
            }}
          />
          <div className="inset">
            <b>Review policy</b>
            <p>
              The required authority reflects cumulative exposure on this
              payment. Eligibility and authority are checked again before
              execution.
            </p>
          </div>
          <h3>Decision history</h3>
          <Data q={history}>
            {(events) => (
              <div className="timeline">
                {events.map((e, i) => (
                  <div key={i}>
                    <Clock />
                    <div>
                      <b>
                        {label(e.status)} · {label(e.role)}
                      </b>
                      <p>{e.reason}</p>
                      <small>{time(e.created_at)}</small>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Data>
          {a.can_decide && a.actions.length > 0 ? (
            <>
              <label>
                Decision reason
                <textarea
                  value={reason}
                  maxLength={300}
                  onChange={(e) => note(e.target.value)}
                  placeholder="Record your review"
                  required
                />
              </label>
              <div className="row wrap">
                {a.actions.map((action) => (
                  <Action
                    key={action}
                    danger={["reject", "cancel"].includes(action)}
                    disabled={
                      !reason.trim() ||
                      (!a.eligible && ["confirm", "approve"].includes(action))
                    }
                    name={label(action)}
                    text={
                      label(action) +
                      " " +
                      money(a.amount, a.currency) +
                      " for order #" +
                      a.order_id +
                      "? This records your decision."
                    }
                    run={() =>
                      api(path + "/" + action, {
                        version: a.version,
                        reason: reason.trim(),
                      })
                    }
                  />
                ))}
              </div>
            </>
          ) : (
            <p>
              {a.status === "PENDING"
                ? "No decision available with your current authority or expiry."
                : a.outcome}
            </p>
          )}
          {(["APPROVED", "EXECUTING"].includes(a.status) ||
            (!a.can_decide && a.status === "PENDING")) && (
            <Action
              name="Reconcile status"
              text="Check for an existing receipt and resume only authorized work."
              run={() => api(path + "/resume", {})}
            />
          )}
        </>
      )}
    </Data>
  );
}
const statuses = [
  "PENDING",
  "APPROVED",
  "EXECUTING",
  "COMPLETED",
  "REJECTED",
  "CANCELLED",
  "FAILED",
  "EXPIRED",
  "REVALIDATION_FAILED",
];
export default function Approvals({ user }: { user: User }) {
  const [url, change] = useSearchParams(),
    id = url.get("id"),
    [open, show] = useState(false),
    [offset, page] = useState(0);
  const [filters, update] = useState<Record<string, string>>({
    status: url.get("status") || "",
  });
  function field(key: string) {
    return {
      value: filters[key] || "",
      onChange: (e: { target: { value: string } }) => {
        update({ ...filters, [key]: e.target.value });
        page(0);
      },
    };
  }
  const query = params({
    ...filters,
    offset,
    limit: 10,
    since: filters.since ? filters.since + "T00:00:00Z" : "",
    until: filters.until ? filters.until + "T23:59:59.999999Z" : "",
  });
  const data = useData<Page<Review>>(base + query, 15000);
  return (
    <>
      <Title
        title={user.role === "customer" ? "Refund requests" : "Approval center"}
        sub="Track each request from submission to its final outcome."
      >
        <button onClick={() => refresh()}>
          <RefreshCw />
          Refresh
        </button>
        {user.role === "customer" && (
          <Link className="button primary" to="/orders?refund=1">
            Request a refund
          </Link>
        )}
      </Title>
      <Panel
        title="Refund queue"
        action={data.data && <small>{data.data.total} requests</small>}
      >
        <div className="row wrap filters">
          <input
            aria-label="Search approvals"
            maxLength={32}
            placeholder="Order number or approval ID"
            {...field("search")}
          />
          <select aria-label="Approval status" {...field("status")}>
            <option value="">All statuses</option>
            {statuses.map((s) => (
              <option key={s} value={s}>
                {label(s)}
              </option>
            ))}
          </select>
          <select
            aria-label="Sort by"
            {...field("sort")}
            value={filters.sort || "newest"}
          >
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="highest">Highest amount</option>
            <option value="lowest">Lowest amount</option>
          </select>
          <button onClick={() => show(!open)}>
            <SlidersHorizontal />
            Filters
          </button>
        </div>
        {open && (
          <div className="row wrap filters">
            {["since", "until", "minimum", "maximum"].map((k) => (
              <label key={k}>
                {label(k)}
                <input
                  type={["since", "until"].includes(k) ? "date" : "number"}
                  min="0"
                  step={k === "minimum" || k === "maximum" ? "0.01" : undefined}
                  {...field(k)}
                />
              </label>
            ))}
            <button
              onClick={() => {
                update({});
                page(0);
              }}
            >
              Reset
            </button>
          </div>
        )}
        <Data q={data}>
          {(d) =>
            d.items.length ? (
              <>
                <div className="table">
                  <table>
                    <thead>
                      <tr>
                        {[
                          "Request",
                          "Order",
                          "Customer",
                          "Amount",
                          "Review",
                          "Risk",
                          "Status",
                          "Created",
                        ].map((s) => (
                          <th key={s}>{s}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {d.items.map((a) => (
                        <tr key={a.id} onClick={() => change({ id: a.id })}>
                          <td>
                            <button
                              className="link"
                              aria-label={"Review order " + a.order_id}
                            >
                              <code>{a.id.slice(0, 8)}</code>
                            </button>
                          </td>
                          <td>#{a.order_id}</td>
                          <td>#{a.customer_id}</td>
                          <td>
                            <strong>{money(a.amount, a.currency)}</strong>
                          </td>
                          <td>{label(a.level)}</td>
                          <td>
                            <Badge value={a.risk} />
                          </td>
                          <td>
                            <Badge value={a.status} />
                          </td>
                          <td>{date(a.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pager size={10} offset={offset} set={page} total={d.total} />
              </>
            ) : (
              <Empty>No requests match these filters</Empty>
            )
          }
        </Data>
      </Panel>
      {id && (
        <Modal title="Refund review" wide close={() => change({})}>
          <ReviewDetail key={id} id={id} />
        </Modal>
      )}
    </>
  );
}
