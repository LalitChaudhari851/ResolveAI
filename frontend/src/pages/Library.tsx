import { Articles } from "./Articles";
import { Inference } from "./Inference";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { BookOpen, ChevronRight, RefreshCw } from "lucide-react";
import { D, params, refresh, useData } from "../api";
import type { Policy, User, Run } from "../types";
import {
  Badge,
  Data,
  Empty,
  Facts,
  label,
  Modal,
  Panel,
  time,
  Title,
} from "../ui/common";
import { Timeline } from "../ui/Timeline";
export function Knowledge({ user }: { user: User }) {
  const [url] = useSearchParams(),
    [s, set] = useState(url.get("q") || ""),
    [current, open] = useState<Policy | null>(null),
    [inventory, show] = useState(false);
  const lib = useData<{ provider: string; docs: Policy[] }>(
      user.role === "administrator" ? "" : D + "/library",
    ),
    tools = useData<{
      server: string;
      transport: string;
      tools: {
        name: string;
        permission: string;
        description: string;
        read_only: boolean;
      }[];
    }>(inventory ? D + "/tools" : "");
  return (
    <>
      <Title
        title="Knowledge base"
        sub="Current synthetic policies for your workspace."
      >
        {user.role === "customer" && (
          <button onClick={() => show(!inventory)}>
            {inventory ? "Policy library" : "Tool inventory"}
          </button>
        )}
      </Title>
      {!inventory && (
        <Articles
          key={s}
          manage={user.role === "manager" || user.role === "administrator"}
          search={s}
        />
      )}
      {user.role === "administrator" ? null : inventory ? (
        <Data q={tools}>
          {(d) => (
            <Panel title={d.server} action={<Badge value={d.transport} />}>
              <p>Registered read tools · Connection status unverified</p>
              {d.tools.map((t) => (
                <div className="between separated" key={t.name}>
                  <div>
                    <code>{t.name}</code>
                    <small>
                      {t.description} · {t.permission}
                    </small>
                  </div>
                  <Badge value={t.read_only ? "Read only" : "Write"} />
                </div>
              ))}
            </Panel>
          )}
        </Data>
      ) : (
        <Data q={lib}>
          {(d) => {
            const docs = d.docs.filter((p) =>
              [p.title, p.section, p.id, p.department, p.text]
                .join(" ")
                .toLowerCase()
                .includes(s.toLowerCase()),
            );
            return (
              <>
                <div className="between filters">
                  <input
                    value={s}
                    placeholder="Search documents"
                    onChange={(e) => set(e.target.value)}
                  />
                  <span className="muted">
                    Assistant provider ·{" "}
                    {d.provider === "trustrag"
                      ? "TrustRAG · Live connection unverified"
                      : d.provider === "local_faq"
                        ? "Local FAQ"
                        : "Synthetic policies"}
                  </span>
                </div>
                <section className="library">
                  {docs.map((p) => (
                    <button
                      className="panel"
                      key={p.id}
                      onClick={() => open(p)}
                    >
                      <div className="between">
                        <i className="tile">
                          <BookOpen />
                        </i>
                        <Badge value={p.access} />
                      </div>
                      <h2>{p.title}</h2>
                      <p>{p.text}</p>
                      <div className="between">
                        <small>
                          {p.department} · v{p.version}
                        </small>
                        <ChevronRight />
                      </div>
                    </button>
                  ))}
                </section>
                {!docs.length && <Empty>No matching documents</Empty>}
              </>
            );
          }}
        </Data>
      )}
      {current && (
        <Modal title={current.title} close={() => open(null)}>
          <h3>{current.section}</h3>
          <p>{current.text}</p>
          <Facts
            values={{
              Citation: current.id,
              Department: current.department,
              Version: current.version,
              Effective: current.date,
              Access: label(current.access),
            }}
          />
        </Modal>
      )}
    </>
  );
}
export function ActivityPage() {
  const [search, set] = useState(""),
    [offset, page] = useState(0),
    [selected, choose] = useState<Run | null>(null);
  const runs = useData<Run[]>(
    D + "/activity" + params({ search, offset }),
    20000,
  );
  return (
    <>
      <Title title="Agent activity" sub="Recorded workflows in this workspace">
        <button onClick={() => refresh()}>
          <RefreshCw />
          Refresh
        </button>
      </Title>
      <Panel
        title="Workflow history"
        action={
          <input
            placeholder="Workflow ID"
            value={search}
            maxLength={32}
            onChange={(e) => {
              set(e.target.value);
              page(0);
            }}
          />
        }
      >
        <Data q={runs}>
          {(list) => (
            <>
              {list.length ? (
                <div className="table">
                  <table>
                    <thead>
                      <tr>
                        {[
                          "Workflow",
                          "Started",
                          "Mode",
                          "Route",
                          "Steps",
                          "Duration",
                          "Status",
                        ].map((h) => (
                          <th key={h}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {list.map((r) => (
                        <tr key={r.id} onClick={() => choose(r)}>
                          <td>
                            <button className="link">
                              <code>{r.id.slice(0, 10)}</code>
                            </button>
                          </td>
                          <td>{time(r.date)}</td>
                          <td>{r.mode}</td>
                          <td>{r.route ? label(r.route) : "—"}</td>
                          <td>{r.steps.length}</td>
                          <td>
                            {r.duration != null
                              ? Math.round(r.duration) + " ms"
                              : "—"}
                          </td>
                          <td>
                            <Badge value={r.status} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <Empty>No recorded workflows</Empty>
              )}
              <div className="row">
                {offset > 0 && (
                  <button onClick={() => page(offset - 25)}>Previous</button>
                )}
                {list.length === 25 && (
                  <button onClick={() => page(offset + 25)}>Next</button>
                )}
              </div>
            </>
          )}
        </Data>
      </Panel>
      <Inference />
      {selected && (
        <Modal title="Workflow inspection" close={() => choose(null)}>
          <Facts
            values={{
              Workflow: selected.id,
              Conversation: selected.conversation,
              Request: selected.inference?.request,
              Routing: selected.inference?.mode,
              Prompt: selected.inference?.prompt,
              Model: selected.model,
              Duration:
                selected.duration == null ? null : selected.duration + " ms",
              Tokens: selected.tokens,
              Retries: selected.retries,
              Error: selected.error,
            }}
          />
          {selected.inference?.calls?.map((c, i) => (
            <section key={i}>
              <h3>
                {label(c.stage)} · {label(c.source)} · {label(c.provider)}
              </h3>
              <Facts
                values={{
                  "Call ID": c.id,
                  Agent: c.agent,
                  Model: c.model,
                  Selection: c.selection,
                  Latency: c.latency == null ? null : c.latency + " ms",
                  Inference:
                    c.inference_ms == null ? null : c.inference_ms + " ms",
                  Tokens: c.total,
                  Validation: c.validation,
                  Health: c.health,
                  Retry: c.retry,
                  Error: c.error,
                  Fallback: c.fallback,
                  "Estimated USD": c.cost,
                }}
              />
            </section>
          ))}
          <h3>Recorded steps</h3>
          <Timeline steps={selected.steps} />
        </Modal>
      )}
    </>
  );
}
