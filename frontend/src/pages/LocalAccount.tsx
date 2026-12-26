import { useState, useEffect } from "react";
import { api } from "../api";
import { Modal } from "../ui/common";

export function LocalAccount() {
  const [enabled, enable] = useState(false);
  const [mode, choose] = useState<"signup" | "forgot-password" | null>(null);
  const [verify, next] = useState(false),
    [busy, wait] = useState(false),
    [status, report] = useState("");
  useEffect(() => {
    let active = true;
    api<{ enabled: boolean }>("/v1/auth/local-enabled")
      .then((r) => {
        if (active) enable(r.enabled);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);
  if (!enabled) return null;
  function reset() {
    choose(null);
    next(false);
    report("");
  }
  return (
    <>
      <div className="row wrap">
        <button
          type="button"
          onClick={() => {
            reset();
            choose("signup");
          }}
        >
          Create customer account
        </button>
        <button
          type="button"
          onClick={() => {
            reset();
            choose("forgot-password");
          }}
        >
          Forgot password?
        </button>
      </div>
      {!mode && status && <p role="status">{status}</p>}
      {mode && (
        <Modal
          title={
            mode === "signup" ? "Create customer account" : "Recover account"
          }
          close={() => {
            if (!busy) reset();
          }}
        >
          <form
            key={String(verify)}
            className="stack"
            onSubmit={async (e) => {
              e.preventDefault();
              const values = Object.fromEntries(new FormData(e.currentTarget));
              wait(true);
              report("");
              try {
                const endpoint = verify
                  ? mode === "signup"
                    ? "verify-email"
                    : "reset-password"
                  : mode;
                await api("/v1/auth/" + endpoint, values);
                if (verify) {
                  reset();
                  report("Account ready. Sign in with your password.");
                } else next(true);
              } catch (err) {
                report(
                  err instanceof Error
                    ? err.message
                    : "Request failed. Try again.",
                );
              } finally {
                wait(false);
              }
            }}
          >
            {verify ? (
              <>
                <p>
                  If eligible, check the local outbox for a code. Codes expire
                  after 20 minutes.
                </p>
                <code>.\\scripts\\dashboard.ps1 -Service outbox</code>
                <label>
                  Verification code
                  <input
                    type="password"
                    name="token"
                    autoComplete="one-time-code"
                    required
                    maxLength={128}
                  />
                </label>
                <label>
                  New password
                  <input
                    name="password"
                    type="password"
                    autoComplete="new-password"
                    required
                    minLength={15}
                    maxLength={128}
                  />
                </label>
                <small>
                  15–128 characters, at least eight distinct characters. Leave
                  out your account name.
                </small>
              </>
            ) : (
              <label>
                Account email
                <input type="email" name="email" required maxLength={254} />
              </label>
            )}
            {status && <p role="alert">{status}</p>}
            <button className="primary" disabled={busy}>
              {busy ? "Working…" : verify ? "Verify and save" : "Send code"}
            </button>
            {!verify && (
              <button type="button" disabled={busy} onClick={() => next(true)}>
                I have a code
              </button>
            )}
          </form>
        </Modal>
      )}
    </>
  );
}
