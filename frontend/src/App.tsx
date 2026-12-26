import Notifications from "./ui/Notifications";
import { lazy, Suspense, useEffect, useState, type ComponentType } from "react";
import {
  Navigate,
  NavLink,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import {
  Activity,
  Archive,
  BookOpen,
  ChartNoAxesCombined,
  CheckCheck,
  ChevronsUpDown,
  ChevronRight,
  CreditCard,
  FileClock,
  House,
  LogOut,
  Menu,
  MessagesSquare,
  Monitor,
  Moon,
  Package,
  PanelLeft,
  Search,
  Settings,
  Sun,
  Users,
  X,
  Building2,
} from "lucide-react";
import { motion } from "motion/react";
import { D, logout, restore, useData, params } from "./api";
import type { Counts, Order, Page, Role, User, Ticket, Review } from "./types";
import { Brand, Empty, label, Modal, Wait } from "./ui/common";
const Login = lazy(() => import("./pages/Login"));
import Customer, { Orders } from "./pages/Customer";
const Assistant = lazy(() => import("./pages/Assistant"));
const Approvals = lazy(() => import("./pages/Approvals"));
const Inbox = lazy(() => import("./pages/Inbox"));
import { Admin, Audit, Profile } from "./pages/Account";
const Knowledge = lazy(() =>
  import("./pages/Library").then((m) => ({ default: m.Knowledge })),
);
const ActivityPage = lazy(() =>
  import("./pages/Library").then((m) => ({ default: m.ActivityPage })),
);
const Analytics = lazy(() => import("./pages/Analytics"));
type Entry = [
  string,
  string,
  typeof House,
  string,
  ComponentType<{ user: User }>,
];
const pages: Entry[] = [
  [
    "/",
    "Overview",
    House,
    "csma",
    ({ user }) =>
      user.role === "customer" ? (
        <Customer />
      ) : user.role === "support" ? (
        <Inbox user={user} />
      ) : user.role === "manager" ? (
        <Analytics overview />
      ) : (
        <Admin overview />
      ),
  ],
  ["/assistant", "AI Assistant", MessagesSquare, "c", Assistant],
  ["/orders", "Orders", Package, "c", () => <Orders />],
  ["/payments", "Payments", CreditCard, "c", () => <Orders payments />],
  ["/inbox", "Support Inbox", Archive, "csm", Inbox],
  ["/approvals", "Approvals", CheckCheck, "csm", Approvals],
  ["/knowledge", "Knowledge Base", BookOpen, "csma", Knowledge],
  ["/activity", "Agent Activity", Activity, "m", ActivityPage],
  ["/analytics", "Analytics", ChartNoAxesCombined, "m", () => <Analytics />],
  ["/users", "Users", Users, "a", () => <Admin />],
  ["/audit", "Audit Logs", FileClock, "ma", Audit],
  ["/settings", "Settings", Settings, "csma", Profile],
];
export function visible(role: Role) {
  return pages.filter((p) => p[3].includes(role[0]));
}
export function Theme({ full = false }: { full?: boolean }) {
  const [mode, setMode] = useState(localStorage.getItem("theme") || "system");
  function change(value: string) {
    localStorage.setItem("theme", value);
    window.dispatchEvent(new Event("theme"));
  }
  useEffect(() => {
    const update = () => {
      const m = localStorage.getItem("theme") || "system";
      setMode(m);
      document.documentElement.dataset.theme = m;
    };
    update();
    window.addEventListener("theme", update);
    return () => window.removeEventListener("theme", update);
  }, []);
  return (
    <div className="switch">
      {[
        ["light", Sun],
        ["dark", Moon],
        ["system", Monitor],
      ].map(([key, I]) => {
        const Icon = I as typeof Sun;
        return (
          <button
            key={String(key)}
            className="icon"
            aria-label={label(String(key)) + " theme"}
            title={label(String(key))}
            aria-pressed={key === mode}
            onClick={() => change(String(key))}
          >
            <Icon />
            {full && label(String(key))}
          </button>
        );
      })}
    </div>
  );
}
function Finder({ user, close }: { user: User; close: () => void }) {
  const [s, set] = useState(""),
    nav = useNavigate();
  const query = params({ search: s, limit: 4 });
  const orders = useData<Page<Order>>(
    s && user.role === "customer" ? D + "/orders" + query : "",
  );
  const tickets = useData<Ticket[]>(
    s && user.role !== "administrator" ? D + "/inbox" + query : "",
  );
  const approvals = useData<Page<Review>>(
    s && user.role !== "administrator" ? "/v1/approvals" + query : "",
  );
  const accounts = useData<User[]>(
    s && user.role === "administrator" ? "/v1/admin/users" + query : "",
  );
  const links = [
    ...visible(user.role)
      .filter((p) => p[1].toLowerCase().includes(s.toLowerCase()))
      .map((p) => [p[0], p[1]]),
    ...(orders.data?.items || []).map((o) => [
      "/orders?id=" + o.id,
      "Order #" + o.id + " · " + o.items[0]?.name,
    ]),
    ...(tickets.data || [])
      .slice(0, 4)
      .map((t) => [
        "/inbox?id=" + t.ticket_id,
        "Ticket #" + t.ticket_id + " · " + t.subject,
      ]),
    ...(approvals.data?.items || []).map((a) => [
      "/approvals?id=" + a.id,
      "Approval · #" + a.order_id + " · " + a.id.slice(0, 7),
    ]),
    ...(accounts.data || []).map((a) => [
      "/users?q=" + encodeURIComponent(a.email),
      a.email,
    ]),
  ];
  return (
    <Modal title="Search workspace" close={close}>
      <input
        autoFocus
        placeholder="Search pages or records"
        maxLength={32}
        value={s}
        onChange={(e) => set(e.target.value)}
      />
      {links.map(([url, name]) => (
        <button
          className="listlink"
          key={url}
          onClick={() => {
            close();
            nav(url);
          }}
        >
          {name}
          <ChevronRight />
        </button>
      ))}
      {!links.length && <Empty>No matching records</Empty>}
    </Modal>
  );
}
function Shell({ user }: { user: User }) {
  const nav = useNavigate(),
    loc = useLocation(),
    items = visible(user.role);
  const [small, collapse] = useState(false),
    [open, drawer] = useState(false),
    [search, find] = useState(false),
    [menu, toggle] = useState(false);
  const counts = useData<Counts>(
    user.role === "administrator" ? "" : D + "/counts",
    20000,
  );
  const me = useData<User>("/v1/auth/me", 60000);
  useEffect(() => {
    if (
      me.data &&
      (me.data.id !== user.id ||
        me.data.role !== user.role ||
        me.data.tenant_id !== user.tenant_id)
    )
      void logout().catch(() => {});
  }, [me.data, user]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        find(true);
      }
      if (e.key === "Escape") {
        drawer(false);
        toggle(false);
      }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  function leave() {
    void logout().catch(() => {});
    nav("/");
  }
  const title = items.find((p) => p[0] === loc.pathname)?.[1];
  return (
    <div
      className={"shell " + (small ? "mini " : "") + (open ? "expanded" : "")}
    >
      {open && (
        <button
          aria-label="Dismiss navigation"
          className="shade"
          onClick={() => drawer(false)}
        />
      )}
      <aside className="nav">
        <div className="between">
          <Brand />
          <button
            className="icon mobile"
            aria-label="Close menu"
            onClick={() => drawer(false)}
          >
            <X />
          </button>
        </div>
        <div className="workspace">
          <Building2 />
          <div>
            <b>Workspace {user.tenant_id}</b>
            <small>Synthetic demo</small>
          </div>
        </div>
        <nav>
          {items.map(([url, name, Icon]) => {
            const badge =
              name === "Approvals"
                ? counts.data?.approvals
                : name === "Support Inbox"
                  ? counts.data?.tickets
                  : 0;
            return (
              <NavLink
                key={url}
                to={url}
                title={name}
                aria-label={name}
                onClick={() => drawer(false)}
              >
                <Icon />
                <span>{name}</span>
                {!!badge && <b>{badge}</b>}
              </NavLink>
            );
          })}
        </nav>
        <div className="profile">
          <button onClick={() => nav("/settings")} className="account">
            <i>{user.email.slice(0, 2).toUpperCase()}</i>
            <span>
              {user.email.split("@")[0]}
              <small>{label(user.role)}</small>
            </span>
          </button>
          <button
            title="Sign out"
            aria-label="Sign out"
            className="icon"
            onClick={leave}
          >
            <LogOut />
          </button>
        </div>
      </aside>
      <div className="main">
        <header>
          <button
            className="icon desktop"
            aria-label="Collapse navigation"
            onClick={() => collapse(!small)}
          >
            <PanelLeft />
          </button>
          <button
            className="icon mobile"
            aria-label="Open menu"
            onClick={() => drawer(true)}
          >
            <Menu />
          </button>
          <span className="crumb">
            Workspace {user.tenant_id} <ChevronRight />
          </span>
          <strong>{title}</strong>
          <div className="grow" />
          <button
            className="search"
            aria-label="Search workspace"
            onClick={() => find(true)}
          >
            <Search />
            <span>Search workspace</span>
            <kbd>Ctrl K</kbd>
          </button>
          {user.role !== "administrator" && <Notifications />}
          <Theme />
          <button
            aria-label="Account menu"
            className="icon account"
            onClick={() => toggle(!menu)}
          >
            <i>{user.email.slice(0, 2).toUpperCase()}</i>
            <ChevronsUpDown />
          </button>
          {menu && (
            <section className="popover">
              <b>{user.email}</b>
              <button
                onClick={() => {
                  toggle(false);
                  nav("/settings");
                }}
              >
                Profile & settings
              </button>
              <button onClick={leave}>Sign out</button>
            </section>
          )}
        </header>
        <motion.main
          key={loc.pathname}
          initial={
            window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
              ? false
              : { opacity: 0.6, y: 3 }
          }
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.15 }}
          className="content"
        >
          <Suspense fallback={<Wait />}>
            <Routes>
              {items.map(([url, , , , Component]) => (
                <Route
                  path={url}
                  key={url}
                  element={<Component user={user} />}
                />
              ))}
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </motion.main>
      </div>
      {search && <Finder user={user} close={() => find(false)} />}
    </div>
  );
}
export default function App() {
  const [user, setUser] = useState<User | null>(),
    [notice, show] = useState("");
  useEffect(() => {
    document.documentElement.dataset.theme =
      localStorage.getItem("theme") || "system";
    const out = () => {
      setUser(null);
      show("");
    };
    let timer: number;
    const alert = (e: Event) => {
      show((e as CustomEvent<string>).detail);
      clearTimeout(timer);
      timer = window.setTimeout(() => show(""), 3600);
    };
    window.addEventListener("signed-out", out);
    window.addEventListener("toast", alert);
    restore().then(setUser).catch(out);
    return () => {
      window.removeEventListener("signed-out", out);
      window.removeEventListener("toast", alert);
      clearTimeout(timer);
    };
  }, []);
  return (
    <>
      {user === undefined ? (
        <Wait />
      ) : user ? (
        <Shell key={user.id} user={user} />
      ) : (
        <Suspense fallback={<Wait />}>
          <Login signedIn={setUser} />
        </Suspense>
      )}
      {notice && (
        <div className="toast" role="status">
          {notice}
        </div>
      )}
    </>
  );
}
