import { useState } from "react";
import {
  ArrowRight,
  Eye,
  EyeOff,
  Boxes,
  ShieldCheck,
  MessagesSquare,
  Check,
  GitBranch,
} from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { login } from "../api";
import type { User } from "../types";
import { Brand } from "../ui/common";
const schema = z.object({
  email: z.email(),
  password: z.string().min(1).max(128),
  tenant_id: z.number().int().positive(),
});
export default function Login({
  signedIn,
}: {
  signedIn: (user: User) => void;
}) {
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<z.infer<typeof schema>>({
    resolver: zodResolver(schema),
    defaultValues: { tenant_id: 1 },
  });
  const [show, setShow] = useState(false),
    [error, setError] = useState(false);
  return (
    <main className="login">
      <div className="signin">
        <Brand />
        <form
          className="stack"
          onSubmit={handleSubmit(async (values) => {
            setError(false);
            try {
              signedIn(await login(values));
            } catch {
              setError(true);
            }
          })}
        >
          <div>
            <h1>Welcome back</h1>
            <p>Sign in to your ResolveAI workspace.</p>
          </div>
          <label>
            Work email
            <input
              type="email"
              autoComplete="username"
              placeholder="you@company.com"
              {...register("email")}
            />
            {errors.email && (
              <small className="error">Enter a valid email.</small>
            )}
          </label>
          <label>
            Password
            <div className="inputline">
              <input
                autoComplete="current-password"
                placeholder="Enter your password"
                type={show ? "text" : "password"}
                {...register("password")}
              />
              <button
                type="button"
                className="icon"
                aria-label={show ? "Hide password" : "Show password"}
                onClick={() => setShow(!show)}
              >
                {show ? <EyeOff /> : <Eye />}
              </button>
            </div>
            {errors.password && (
              <small className="error">Enter your password.</small>
            )}
          </label>
          <label>
            Workspace ID
            <input
              type="number"
              min="1"
              {...register("tenant_id", { valueAsNumber: true })}
            />
            {errors.tenant_id && (
              <small className="error">Use a positive workspace number.</small>
            )}
          </label>
          {error && (
            <div role="alert" className="error">
              Sign-in failed. Check your details and workspace or try again
              later.
            </div>
          )}
          <button className="primary" disabled={isSubmitting}>
            {isSubmitting ? "Signing in…" : "Sign in"}
            <ArrowRight />
          </button>
        </form>
        <span className="muted row">
          <ShieldCheck />
          Local workspace · Synthetic data
        </span>
      </div>
      <section className="intro">
        <div className="intro-inner">
          <div className="eyebrow">RESOLVEAI / OPERATIONS</div>
          <h1>One workspace for every support decision.</h1>
          <p>
            Follow a request from the first customer message to a verified
            resolution.
          </p>
          <div className="rail">
            {[
              [MessagesSquare, "Customer request", "Assistant"],
              [GitBranch, "Evidence & eligibility", "Specialists"],
              [ShieldCheck, "Human review", "Approvals"],
              [Boxes, "Verified outcome", "Operations"],
            ].map(([I, t, s], i) => {
              const Icon = I as typeof Boxes;
              return (
                <div key={i}>
                  <span>
                    <Icon />
                  </span>
                  <strong>{String(t)}</strong>
                  <small>{String(s)}</small>
                  {i === 3 && <Check />}
                </div>
              );
            })}
          </div>
        </div>
      </section>
    </main>
  );
}
