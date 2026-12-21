import { Inference } from "./Inference";
import { useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  ResponsiveContainer,
  Tooltip,
  CartesianGrid,
  PieChart,
  Pie,
  Cell,
} from "recharts";
import { D, refresh, useData } from "../api";
import type { Analytics as Metrics, Audit, Page, Review } from "../types";
import {
  Badge,
  Data,
  Empty,
  label,
  money,
  Panel,
  time,
  Title,
} from "../ui/common";
const colors = [
  "#645bea",
  "#14b8a6",
  "#f59e0b",
  "#e85d75",
  "#48a4dc",
  "#946ae4",
  "#64748b",
  "#f97316",
  "#84cc16",
];
function Distribution({ values }: { values: Record<string, number> }) {
  const rows = Object.entries(values).map(([k, value]) => ({
    name: label(k),
    value,
  }));
  return rows.length ? (
    <div className="distribution">
      <div style={{ height: 174, width: 170 }}>
        <ResponsiveContainer initialDimension={{ width: 170, height: 174 }}>
          <PieChart>
            <Pie
              data={rows}
              dataKey="value"
              innerRadius={48}
              outerRadius={70}
              paddingAngle={2}
              isAnimationActive={false}
            >
              {rows.map((r, i) => (
                <Cell key={r.name} fill={colors[i]} />
              ))}
            </Pie>
            <Tooltip />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <div className="grow">
        {rows.map((r, i) => (
          <div className="between small" key={r.name}>
            <span>
              <em style={{ background: colors[i] }} />
              {r.name}
            </span>
            <b>{r.value}</b>
          </div>
        ))}
      </div>
    </div>
  ) : (
    <Empty>No records in this period</Empty>
  );
}
function Graph({ d, k }: { d: Metrics; k: "tickets" | "refunds" }) {
  const color = k === "tickets" ? colors[0] : colors[1];
  return d.series.some((row) => row[k]) ? (
    <div style={{ height: 226 }} aria-label={k + " by day"}>
      <ResponsiveContainer initialDimension={{ width: 170, height: 174 }}>
        <AreaChart data={d.series} margin={{ right: 14, top: 8 }}>
          <defs>
            <linearGradient id={k} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity=".2" />
              <stop offset="100%" stopColor={color} stopOpacity=".015" />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="var(--line)" />
          <XAxis
            dataKey="date"
            tickFormatter={(s) => s.slice(5)}
            minTickGap={32}
            tickLine={false}
            axisLine={false}
          />
          <YAxis
            width={28}
            allowDecimals={false}
            tickLine={false}
            axisLine={false}
          />
          <Tooltip
            contentStyle={{
              background: "var(--surface)",
              borderColor: "var(--line)",
            }}
          />
          <Area
            name={label(k)}
            type="linear"
            stroke={color}
            strokeWidth={2.5}
            dataKey={k}
            fill={"url(#" + k + ")"}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  ) : (
    <Empty>No {k} recorded for this cohort</Empty>
  );
}
export default function Analytics({
  overview = false,
}: {
  overview?: boolean;
}) {
  const [days, set] = useState(30);
  const q = useData<Metrics>(D + "/analytics?days=" + days, 20000),
    reviews = useData<Page<Review>>(
      "/v1/approvals?status=PENDING&limit=5",
      20000,
    ),
    audit = useData<Audit[]>("/v1/operations/audit?limit=5", 20000);
  return (
    <>
      <Title
        title={overview ? "Operations overview" : "Analytics"}
        sub={
          "Created in selected period · Updated " +
          (q.dataUpdatedAt
            ? new Date(q.dataUpdatedAt).toLocaleTimeString()
            : "…")
        }
      >
        <select
          aria-label="Date range"
          value={days}
          onChange={(e) => set(+e.target.value)}
        >
          {[7, 30, 90, 365].map((n) => (
            <option key={n} value={n}>
              Last {n} days
            </option>
          ))}
        </select>
        <button onClick={() => refresh()}>
          <RefreshCw />
          Refresh
        </button>
      </Title>
      <Data q={q}>
        {(d) => (
          <>
            <div className="panel stats">
              {Object.entries({
                "Total tickets": d.tickets,
                "Open tickets": d.open,
                "Pending reviews": d.pending,
                Approved: d.approved,
                Rejected: d.rejected,
                "Avg. approval":
                  d.average != null ? Math.round(d.average) + "s" : "—",
              }).map(([k, v]) => (
                <div key={k}>
                  <small>{k}</small>
                  <strong>{v}</strong>
                </div>
              ))}
            </div>
            <div className="cols">
              <Panel title="Ticket volume">
                <Graph d={d} k="tickets" />
              </Panel>
              <Panel title="Approval outcomes">
                <Distribution values={d.status} />
              </Panel>
              <Panel
                title="Completed refunds"
                action={
                  <small>
                    Approved value ·{" "}
                    {Object.entries(d.values)
                      .map(([c, v]) => money(v, c))
                      .join(", ") || "—"}
                  </small>
                }
              >
                <Graph d={d} k="refunds" />
              </Panel>
              <Panel title="Ticket priority">
                <Distribution values={d.priority} />
              </Panel>
            </div>
          </>
        )}
      </Data>
      {!overview && <Inference days={days} />}
      <div className="cols">
        <Panel
          title="Awaiting review"
          action={<Link to="/approvals">Open queue</Link>}
        >
          <Data q={reviews}>
            {(r) =>
              r.items.length ? (
                r.items.map((a) => (
                  <Link
                    className="listlink"
                    key={a.id}
                    to={"/approvals?id=" + a.id}
                  >
                    Order #{a.order_id} · {money(a.amount, a.currency)}
                    <Badge value={a.level} />
                  </Link>
                ))
              ) : (
                <Empty>Queue is clear</Empty>
              )
            }
          </Data>
        </Panel>
        <Panel
          title="Recent activity"
          action={<Link to="/audit">View log</Link>}
        >
          <Data q={audit}>
            {(list) =>
              list.length ? (
                list.map((e, i) => (
                  <Link
                    className="listlink"
                    key={i}
                    to={"/approvals?id=" + e.approval_id}
                  >
                    <Badge value={e.status} />
                    <small>
                      {e.refund_id
                        ? "Receipt #" + e.refund_id
                        : time(e.created_at)}
                    </small>
                  </Link>
                ))
              ) : (
                <Empty>No decisions yet</Empty>
              )
            }
          </Data>
        </Panel>
      </div>
    </>
  );
}
