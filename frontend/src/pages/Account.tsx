import { EditAccount } from "./Requests";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { UserPlus } from "lucide-react";
import { api, clearSession, logout, params, refresh, useData } from "../api";
import {
  Action,
  Badge,
  Data,
  Empty,
  Facts,
  label,
  Modal,
  Panel,
  time,
  Title,
  toast,
} from "../ui/common";
import type { Audit as Entry, EventLog, User, Session } from "../types";
import { Theme } from "../App";
const users = "/v1/admin/users";
function Credentials({
  create = false,
  done,
}: {
  create?: boolean;
  done: () => void;
}) {
  const [role, set] = useState("support"),
    [busy, wait] = useState(false),
    [error, fail] = useState("");
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    wait(true);
    try {
      await api(
        create ? users : "/v1/auth/change-password",
        create
          ? {
              email: data.get("email"),
              password: data.get("new"),
              role,
              ...(role === "customer"
                ? { customer_id: Number(data.get("customer")) }
                : {}),
            }
          : {
              current_password: data.get("old"),
              new_password: data.get("new"),
            },
      );
      done();
      if (create) {
        void refresh();
        toast("Account created");
      }
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <form className="stack" onSubmit={save}>
      {create ? (
        <>
          <label>
            Email
            <input name="email" type="email" required />
          </label>
          <label>
            Role
            <select value={role} onChange={(e) => set(e.target.value)}>
              <option value="support">Support</option>
              <option value="manager">Manager</option>
              <option value="customer">Customer</option>
            </select>
          </label>
          {role === "customer" && (
            <label>
              Customer ID
              <input name="customer" type="number" min="1" required />
            </label>
          )}
        </>
      ) : (
        <label>
          Current password
          <input
            name="old"
            type="password"
            autoComplete="current-password"
            required
          />
        </label>
      )}
      <label>
        {create ? "Initial" : "New"} password
        <input
          name="new"
          autoComplete="new-password"
          type="password"
          minLength={15}
          maxLength={128}
          required
        />
        <small>
          Use 15–128 characters, at least eight distinct characters and no
          account name.
        </small>
      </label>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <button className="primary" disabled={busy}>
        {create ? "Create account" : "Change password and sign out"}
      </button>
    </form>
  );
}
function Manage({ u, close }: { u: User; close: () => void }) {
  const path = users + "/" + u.id,
    role = u.role === "support" ? "manager" : "support";
  const sessions = useData<Session[]>(path + "/sessions");
  return (
    <Modal title="Manage account" close={close}>
      <b>{u.email}</b>
      {u.role !== "administrator" && <EditAccount user={u} close={close} />}
      <Facts
        values={{
          Workspace: u.tenant_id,
          Role: label(u.role),
          Membership: u.membership_active ? "Active" : "Suspended",
          "Last login": u.last_login ? time(u.last_login) : "—",
          "Active sessions": sessions.data?.length,
        }}
      />
      {u.role !== "administrator" && (
        <div className="row wrap">
          {u.role !== "customer" && (
            <Action
              name={"Change to " + role}
              text={"Change this staff role and revoke active sessions?"}
              run={() => api(path, { role }, "PATCH")}
              done={close}
            />
          )}
          <Action
            name={
              u.membership_active ? "Suspend membership" : "Restore membership"
            }
            text="Update workspace membership and revoke active sessions?"
            run={() =>
              api(path, { membership_active: !u.membership_active }, "PATCH")
            }
            done={close}
          />
          <Action
            danger
            name="Revoke sessions"
            text="Sign this user out of this workspace?"
            run={() => api(path + "/sessions", undefined, "DELETE")}
            done={close}
          />
          <Action
            danger={u.active}
            name={u.active ? "Disable account" : "Enable account"}
            text="Change account access and invalidate active sessions?"
            run={() => api(path + (u.active ? "/disable" : "/enable"), {})}
            done={close}
          />
        </div>
      )}
    </Modal>
  );
}
export function Admin({ overview = false }: { overview?: boolean }) {
  const [url] = useSearchParams(),
    [search, set] = useState(url.get("q") || ""),
    [offset, page] = useState(0),
    [role, pick] = useState(""),
    [create, show] = useState(false),
    [target, select] = useState<User>();
  const list = useData<User[]>(users + params({ role, search, offset }));
  return (
    <>
      <Title
        title={overview ? "Workspace administration" : "Users"}
        sub="Manage accounts, roles and workspace access."
      >
        <button className="primary" onClick={() => show(true)}>
          <UserPlus />
          Add user
        </button>
      </Title>
      <Panel
        title="Workspace members"
        action={<Link to="/audit">Security events</Link>}
      >
        <div className="row filters wrap">
          <input
            value={search}
            placeholder="Search users"
            onChange={(e) => {
              set(e.target.value);
              page(0);
            }}
          />
          <select
            value={role}
            aria-label="Role"
            onChange={(e) => {
              pick(e.target.value);
              page(0);
            }}
          >
            <option value="">All roles</option>
            {["administrator", "customer", "support", "manager"].map((r) => (
              <option key={r} value={r}>
                {label(r)}
              </option>
            ))}
          </select>
        </div>
        <Data q={list}>
          {(rows) => (
            <>
              {rows.length ? (
                <div className="table">
                  <table>
                    <thead>
                      <tr>
                        {[
                          "User",
                          "Role",
                          "Workspace",
                          "Account",
                          "Membership",
                          "Last sign-in",
                        ].map((h) => (
                          <th key={h}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((u) => (
                        <tr key={u.id} onClick={() => select(u)}>
                          <td>
                            <button className="link">{u.email}</button>
                          </td>
                          <td>{label(u.role)}</td>
                          <td>{u.tenant_id}</td>
                          <td>
                            <Badge value={u.active ? "active" : "disabled"} />
                          </td>
                          <td>
                            {u.membership_active ? "Active" : "Suspended"}
                          </td>
                          <td>{u.last_login ? time(u.last_login) : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <Empty>No matching accounts</Empty>
              )}
              <Pages offset={offset} page={page} next={rows.length === 25} />
            </>
          )}
        </Data>
      </Panel>
      {create && (
        <Modal title="New user" close={() => show(false)}>
          <Credentials create done={() => show(false)} />
        </Modal>
      )}
      {target && <Manage u={target} close={() => select(undefined)} />}
    </>
  );
}
function Pages({
  offset,
  page,
  next,
}: {
  offset: number;
  page: (v: number) => void;
  next: boolean;
}) {
  return (
    <div className="row">
      {offset > 0 && (
        <button onClick={() => page(offset - 25)}>Previous</button>
      )}
      {next && <button onClick={() => page(offset + 25)}>Next</button>}
    </div>
  );
}
export function Audit({ user }: { user: User }) {
  const admin = user.role === "administrator",
    [offset, page] = useState(0);
  const q = useData<(Entry | EventLog)[]>(
    (admin ? "/v1/admin/security-events" : "/v1/operations/audit") +
      "?offset=" +
      offset,
    15000,
  );
  return (
    <>
      <Title
        title={admin ? "Security events" : "Operations audit"}
        sub="Workspace event history · Newest first"
      />
      <section className="panel">
        <Data q={q}>
          {(rows) => (
            <>
              {!rows.length && <Empty>No events recorded</Empty>}
              {rows.map((r, i) => (
                <div className="between separated" key={i}>
                  {"kind" in r ? (
                    <>
                      <div>
                        <b>{r.kind}</b>
                        <small>
                          {r.resource} ·{" "}
                          {r.actor_id?.slice(0, 8) || "Unknown actor"} ·{" "}
                          {r.reason}
                        </small>
                      </div>
                      <Badge value={r.outcome} />
                    </>
                  ) : (
                    <>
                      <div>
                        <Link to={"/approvals?id=" + r.approval_id}>
                          Request {r.approval_id.slice(0, 8)}
                        </Link>
                        <small>
                          {label(r.role)}{" "}
                          {r.refund_id ? " · Receipt #" + r.refund_id : ""}
                        </small>
                      </div>
                      <Badge value={r.status} />
                    </>
                  )}
                  <small>{time(r.created_at)}</small>
                </div>
              ))}
              <Pages offset={offset} page={page} next={rows.length === 25} />
            </>
          )}
        </Data>
      </section>
    </>
  );
}
export function Profile({ user }: { user: User }) {
  const q = useData<Session[]>("/v1/auth/sessions");
  return (
    <>
      <Title
        title="Settings"
        sub="Your profile, display and account security."
      />
      <div className="cols">
        <div className="stack">
          <Panel title="Profile">
            <Facts
              values={{
                Email: user.email,
                Role: label(user.role),
                Workspace: user.tenant_id,
              }}
            />
            <h3>Appearance</h3>
            <Theme full />
          </Panel>
          <Panel title="Sessions">
            <Data q={q}>
              {(list) =>
                list.map((s) => (
                  <div className="between separated" key={s.id}>
                    <div>
                      <b>{s.current ? "This session" : "Session"}</b>
                      <small>
                        {time(s.created_at)} · Expires {time(s.expires_at)}
                      </small>
                    </div>
                    {!s.current && (
                      <Action
                        name="Revoke"
                        danger
                        text="Sign out this session?"
                        run={() =>
                          api("/v1/auth/sessions/" + s.id, undefined, "DELETE")
                        }
                      />
                    )}
                  </div>
                ))
              }
            </Data>
            <Action
              name="Sign out everywhere"
              danger
              text="Revoke all your sessions?"
              run={() => logout(true)}
            />
          </Panel>
        </div>
        <Panel title="Change password">
          <Credentials done={clearSession} />
        </Panel>
      </div>
    </>
  );
}
