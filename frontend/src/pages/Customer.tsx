import { OrderActions } from "./Requests";
import { useRef, useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Box,
  ChevronRight,
  Headphones,
  Keyboard,
  MessageCircle,
  Package,
  Truck,
  Usb,
  WalletCards,
  Undo2,
  Monitor,
  Lamp,
  Mouse,
  Camera,
  Speaker,
  CheckCircle2,
  ShieldCheck,
} from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { api, D, HttpError, params, randomId, useData } from "../api";
import {
  Action,
  Badge,
  Data,
  date,
  Empty,
  Facts,
  Modal,
  money,
  Pager,
  Panel,
  time,
  Title,
} from "../ui/common";
import type { Counts, Order, Page, Thread, Ticket } from "../types";

function Product({ o }: { o: Order }) {
  const name = o.items[0]?.name || "Order";
  const Icon =
    [
      Headphones,
      Keyboard,
      Usb,
      Monitor,
      Lamp,
      Speaker,
      Monitor,
      Camera,
      Mouse,
      Headphones,
    ][o.id - 1001] || Package;
  return (
    <div className="row product">
      <i className={"tile c" + (o.id % 4)}>
        <Icon />
      </i>
      <div>
        <strong>{name}</strong>
        <small>
          #{o.id} · {date(o.date)}
        </small>
      </div>
    </div>
  );
}
function OrderRows({
  orders,
  payments = false,
}: {
  orders: Order[];
  payments?: boolean;
}) {
  return orders.length ? (
    <div>
      {orders.map((o) => (
        <Link
          key={o.id}
          className="orderRow"
          to={(payments ? "/payments" : "/orders") + "?id=" + o.id}
        >
          <Product o={o} />
          <span className="muted extra">
            {payments ? o.method : money(o.amount, o.currency)}
          </span>
          <Badge value={payments ? o.payment : o.status} />
          {payments && <strong>{money(o.amount, o.currency)}</strong>}
          <ChevronRight />
        </Link>
      ))}
    </div>
  ) : (
    <Empty>No orders found</Empty>
  );
}
export default function Customer() {
  const stats = useData<Counts>(D + "/counts"),
    orders = useData<Page<Order>>(D + "/orders?limit=6"),
    threads = useData<Thread[]>(D + "/threads"),
    tickets = useData<Ticket[]>(D + "/inbox?status=open");
  const shipment = orders.data?.items.find((o) => o.status === "shipped");
  return (
    <>
      <Title
        title={"Welcome back" + (stats.data ? ", " + stats.data.name : "")}
        sub="Here’s what’s happening with your orders and requests."
      >
        <Link className="button primary" to="/assistant">
          <MessageCircle />
          Ask ResolveAI
        </Link>
      </Title>
      <div className="summary panel">
        {[
          {
            name: "Active orders",
            Icon: Box,
            n: stats.data?.active,
            url: "/orders",
          },
          {
            name: "Pending refunds",
            Icon: Undo2,
            n: stats.data?.approvals,
            url: "/approvals",
          },
          {
            name: "Open tickets",
            Icon: MessageCircle,
            n: stats.data?.tickets,
            url: "/inbox",
          },
        ].map(({ name, Icon, n, url }, i) => (
          <Link to={url} key={name}>
            <i className={"tile c" + i}>
              <Icon />
            </i>
            <div>
              <span>{name}</span>
              <strong>{n ?? "—"}</strong>
            </div>
            <ArrowUpRight />
          </Link>
        ))}
      </div>
      <div className="quick">
        {[
          ["Track an order", "/orders", Truck],
          ["Request a refund", "/orders?refund=1", Undo2],
          ["Check payment", "/payments", WalletCards],
          ["Return policy", "/knowledge?q=return", BookOpen],
          [
            "Get support",
            "/assistant?ask=I%20need%20human%20support",
            MessageCircle,
          ],
        ].map(([name, url, I]) => {
          const Icon = I as typeof Truck;
          return (
            <Link className="button" key={String(name)} to={String(url)}>
              <Icon />
              {String(name)}
            </Link>
          );
        })}
      </div>
      <div className="cols">
        <div className="stack">
          <Panel
            title="Recent orders"
            action={
              <Link to="/orders">
                View all <ArrowRight />
              </Link>
            }
          >
            <Data q={orders}>
              {(data) => <OrderRows orders={data.items} />}
            </Data>
          </Panel>
          <Panel
            title="Support activity"
            action={
              <Link to="/inbox">
                Inbox <ArrowRight />
              </Link>
            }
          >
            <Data q={tickets}>
              {(list) =>
                list.length ? (
                  list.slice(0, 3).map((t) => (
                    <Link
                      className="listlink"
                      key={t.ticket_id}
                      to={"/inbox?id=" + t.ticket_id}
                    >
                      {t.subject}
                      <small>{time(t.updated)}</small>
                    </Link>
                  ))
                ) : (
                  <Empty>No open tickets</Empty>
                )
              }
            </Data>
          </Panel>
        </div>
        <div className="stack">
          {shipment && (
            <Panel title="In transit" action={<Badge value="shipped" />}>
              <Product o={shipment} />
              <Journey o={shipment} />
              <Link className="button full" to={"/orders?id=" + shipment.id}>
                Shipment details <ArrowRight />
              </Link>
            </Panel>
          )}
          <Panel
            title="Conversations"
            action={<Link to="/assistant">New chat</Link>}
          >
            <Data q={threads}>
              {(list) =>
                list.length ? (
                  list.slice(0, 4).map((t) => (
                    <Link
                      className="listlink"
                      key={t.id}
                      to={"/assistant?id=" + encodeURIComponent(t.id)}
                    >
                      <MessageCircle />
                      <div>
                        {t.title}
                        <small>{time(t.date)}</small>
                      </div>
                    </Link>
                  ))
                ) : (
                  <Empty>Start a chat to see it here</Empty>
                )
              }
            </Data>
          </Panel>
        </div>
      </div>
    </>
  );
}
function Journey({ o }: { o: Order }) {
  const items =
    o.status === "cancelled"
      ? ["Placed", "Cancelled"]
      : ["Placed", "Shipped", "Delivered"];
  return (
    <div className="journey">
      {items.map((name, i) => (
        <div
          key={name}
          className={
            i <= items.findIndex((t) => t.toLowerCase() === o.status)
              ? "passed"
              : ""
          }
        >
          <CheckCircle2 />
          {name}
        </div>
      ))}
    </div>
  );
}
function cents(value: string) {
  const [whole, fraction = ""] = value.split(".");
  return BigInt(whole + fraction.padEnd(2, "0"));
}

function OrderDetail({ o }: { o: Order }) {
  const [amount, set] = useState(""),
    [reason, note] = useState("");
  const attempt = useRef<{
    payload: string;
    key: string;
    uncertain: boolean;
  } | null>(null);
  const invalid =
    !!amount &&
    (!/^\d{1,12}(\.\d{1,2})?$/.test(amount) ||
      cents(amount) <= 0n ||
      !o.available ||
      cents(amount) > cents(o.available));
  const nav = useNavigate();
  const path =
    "/assistant?ask=" + encodeURIComponent("Where is my order " + o.id + "?");
  return (
    <>
      <Product o={o} />
      <Journey o={o} />
      {o.items.map((item) => (
        <div key={item.name} className="between">
          {item.quantity} × {item.name}
          <b>{money(item.price, o.currency)} each</b>
        </div>
      ))}
      <Facts
        values={{
          "Order total": money(o.amount, o.currency),
          Payment: <Badge value={o.payment} />,
          "Payment reference": "#" + o.payment_id + " · " + o.method,
          "Refund eligibility": o.available
            ? money(o.available, o.currency) + " available"
            : "Currently ineligible",
        }}
      />
      <OrderActions order={o} />
      {o.refunds.map((r) => (
        <div className="between" key={r.id}>
          Refund #{r.id} · {date(r.date)} · {money(r.amount, o.currency)}{" "}
          <Badge value={r.status} />
        </div>
      ))}
      {o.available && (
        <div className="inset stack">
          <h3>
            <ShieldCheck />
            Request a refund
          </h3>
          <label>
            Amount ({o.currency})
            <input
              placeholder={"Full balance · " + o.available}
              aria-invalid={invalid}
              value={amount}
              inputMode="decimal"
              onChange={(e) => set(e.target.value)}
            />
          </label>
          {invalid && (
            <p role="alert" className="error">
              Enter a positive amount up to {o.available} {o.currency}.
            </p>
          )}
          <label>
            Reason
            <textarea
              maxLength={300}
              value={reason}
              onChange={(e) => note(e.target.value)}
              placeholder="Describe the issue"
            />
          </label>
          <Action
            name="Submit request"
            text={
              "Request " +
              (amount || o.available) +
              " " +
              o.currency +
              " for order #" +
              o.id +
              "? Review is required before money moves."
            }
            disabled={!reason.trim() || invalid}
            run={async () => {
              const body = {
                order_id: o.id,
                reason,
                ...(amount ? { amount, currency: o.currency } : {}),
              };
              const payload = JSON.stringify(body);
              if (attempt.current?.payload !== payload) {
                if (attempt.current?.uncertain)
                  throw new Error(
                    "The previous request is unconfirmed. Retry the original details or check Approvals.",
                  );
                attempt.current = {
                  payload,
                  key: randomId(),
                  uncertain: false,
                };
              }
              const current = attempt.current;
              const r = await api<{ approval_id: string | null }>(
                "/v1/mock/refunds",
                body,
                "POST",
                undefined,
                current.key,
              ).catch((error: unknown) => {
                if (
                  !(error instanceof HttpError) ||
                  !error.status ||
                  error.status >= 500
                )
                  current.uncertain = true;
                throw error;
              });
              current.uncertain = false;
              if (!r.approval_id)
                throw new Error("No proposal created. Check eligibility.");
              nav("/approvals?id=" + r.approval_id);
            }}
          />
        </div>
      )}
      <Link to={path}>
        Ask about this order <ArrowRight />
      </Link>
    </>
  );
}
export function Orders({ payments = false }: { payments?: boolean }) {
  const [url, update] = useSearchParams(),
    [query, set] = useState(""),
    [offset, page] = useState(0);
  const list = useData<Page<Order>>(
      D + "/orders" + params({ search: query, offset }),
    ),
    id = url.get("id"),
    detail = useData<Order>(id ? D + "/orders/" + encodeURIComponent(id) : "");
  return (
    <>
      <Title
        title={
          payments
            ? "Payments"
            : url.has("refund")
              ? "Choose an order to refund"
              : "Orders"
        }
        sub={
          payments
            ? "Check payment status, method and refund history."
            : "Select an order to view delivery details and refund eligibility."
        }
      >
        <input
          placeholder="Search by product or order"
          value={query}
          onChange={(e) => {
            set(e.target.value);
            page(0);
          }}
        />
      </Title>
      <section className="panel">
        <Data q={list}>
          {(data) => (
            <>
              <OrderRows orders={data.items} payments={payments} />
              <Pager total={data.total} offset={offset} set={page} />
            </>
          )}
        </Data>
      </section>
      {id && (
        <Modal title={"Order #" + id} close={() => update({})}>
          <Data q={detail}>{(o) => <OrderDetail o={o} />}</Data>
        </Modal>
      )}
    </>
  );
}
