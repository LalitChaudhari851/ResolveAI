import { D, useData } from "../api";
import { Panel, Data, Facts, label } from "../ui/common";

type Summary = {
  workflows: number;
  modes: Record<string, number>;
  routes: Record<string, number>;
  providers: Record<string, number>;
  tools: Record<string, number>;
  health: Record<string, string>;
  requests: number;
  simulated: number;
  retries: number;
  fallbacks: number;
  error_rate: number | null;
  input: number | null;
  output: number | null;
  tokens: number | null;
  usd: string | null;
  p50: number | null;
  p95: number | null;
};

function lines(values: Record<string, number | string>) {
  return (
    Object.entries(values)
      .map(([k, v]) => label(k) + " · " + v)
      .join("   /   ") || "—"
  );
}
function latency(n: number | null) {
  return n === null ? "—" : n + " ms";
}

export function Inference({ days = 30 }: { days?: number }) {
  const q = useData<Summary>(D + "/inference?days=" + days, 20000);
  return (
    <Panel
      title="Inference & tools"
      action={<small>Last {days} days · Up to 500 workflows</small>}
    >
      <Data q={q}>
        {(d) => (
          <>
            {!d.workflows ? (
              <p>No instrumented workflows in this period.</p>
            ) : (
              <>
                <div className="stats">
                  {Object.entries({
                    Workflows: d.workflows,
                    "Model requests": d.requests,
                    "Total tokens": d.tokens,
                    "P50 latency": latency(d.p50),
                    "P95 latency": latency(d.p95),
                    "Error rate":
                      d.error_rate === null ? "—" : d.error_rate + "%",
                  }).map(([name, v]) => (
                    <div key={name}>
                      <small>{name}</small>
                      <strong>{v ?? "—"}</strong>
                    </div>
                  ))}
                </div>
                {!d.requests && (
                  <p className="hint">
                    No live model requests recorded. Offline workflows and
                    simulated calls are excluded from model usage.
                  </p>
                )}
                <div className="cols">
                  <Facts
                    values={{
                      "Routing mode": lines(d.modes),
                      Routes: lines(d.routes),
                      "Top tools": lines(d.tools),
                      "Simulated calls": d.simulated,
                    }}
                  />
                  <Facts
                    values={{
                      "Provider requests": lines(d.providers),
                      "Last observed health": lines(d.health),
                      "Retries / fallbacks": d.retries + " / " + d.fallbacks,
                      "Input / output tokens":
                        (d.input ?? "—") + " / " + (d.output ?? "—"),
                      "Estimated cost": d.usd === null ? "—" : "USD " + d.usd,
                    }}
                  />
                </div>
                <small>
                  Ollama runs locally. Groq is external. Missing usage and
                  unpriced calls leave totals unavailable.
                </small>
              </>
            )}
          </>
        )}
      </Data>
    </Panel>
  );
}
