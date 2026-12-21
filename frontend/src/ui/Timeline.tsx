import { Link } from "react-router-dom";
import { BookOpen, CheckCircle2 } from "lucide-react";
import type { Step } from "../types";
import { label } from "./common";
export function Timeline({
  steps,
  simple = false,
}: {
  steps: Step[];
  simple?: boolean;
}) {
  return (
    <div className="timeline">
      {steps.map((s, i) => (
        <div key={i}>
          <CheckCircle2 />
          <div>
            <strong>
              {simple ? label(s.agent) + " assistant" : label(s.tool)}
            </strong>
            <small>
              {[
                label(s.status),
                s.duration != null ? Math.round(s.duration) + " ms" : null,
                ...(simple ? [] : [s.agent, s.transport, s.provider]),
              ]
                .filter(Boolean)
                .join(" · ")}
            </small>
            {s.sources.map((c) => (
              <Link key={c.id} to={"/knowledge?q=" + c.id}>
                <BookOpen />
                {c.title} · {c.section}
              </Link>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
