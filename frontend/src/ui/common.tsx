import { useRef, useEffect, type ReactNode } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Inbox,
  LoaderCircle,
  RefreshCw,
  X,
} from "lucide-react";
import { useMutation, type UseQueryResult } from "@tanstack/react-query";
import { refresh } from "../api";
export const label = (s: string) =>
  s
    ?.toLowerCase()
    .replaceAll("_", " ")
    .replace(/^./, (a) => a.toUpperCase());
export const date = (s?: string | null) =>
  s
    ? new Date(s).toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
      })
    : "—";
export const time = (s?: string) =>
  s
    ? new Date(s).toLocaleString("en-US", {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      })
    : "—";
export const money = (s: string, c = "USD") =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: c }).format(
    Number(s),
  );
export function toast(text: string) {
  window.dispatchEvent(new CustomEvent("toast", { detail: text }));
}
export function Brand() {
  return (
    <div className="brand">
      <img width="32" height="32" src="/resolve.svg" alt="" />
      ResolveAI
    </div>
  );
}
export function Badge({ value }: { value: string }) {
  return <span className={"badge " + value.toLowerCase()}>{label(value)}</span>;
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="empty">
      <Inbox size={24} />
      {children}
    </div>
  );
}
export function Wait() {
  return <div role="status" aria-label="Loading" className="skeleton" />;
}
export function Data<T>({
  q,
  children,
}: {
  q: UseQueryResult<T, Error>;
  children: (data: T) => ReactNode;
}) {
  if (q.isError)
    return (
      <div className="empty" role="alert">
        {q.error.message}
        <button onClick={() => q.refetch()}>
          <RefreshCw />
          Try again
        </button>
      </div>
    );
  if (q.data === undefined) return <Wait />;
  return <>{children(q.data)}</>;
}
export function Modal({
  title,
  children,
  close,
  wide = false,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={wide ? "wide" : ""}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <div className="between">
        <h2>{title}</h2>
        <button className="icon" onClick={close} aria-label="Close">
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
export function Action({
  name,
  text,
  run,
  done,
  disabled,
  danger,
}: {
  name: string;
  text: string;
  run: () => Promise<unknown>;
  done?: () => void;
  disabled?: boolean;
  danger?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const m = useMutation({
    mutationFn: run,
    onSuccess: () => {
      ref.current?.close();
      toast(name + " · Saved");
      void refresh();
      done?.();
    },
    onError: () => void refresh(),
  });
  return (
    <>
      <button
        className={danger ? "danger" : "primary"}
        disabled={disabled || m.isPending}
        onClick={() => {
          m.reset();
          ref.current?.showModal();
        }}
      >
        {name}
      </button>
      <dialog
        aria-label={name}
        ref={ref}
        onCancel={(e) => {
          if (m.isPending) e.preventDefault();
        }}
      >
        <h2>{name}?</h2>
        <p>{text}</p>
        {m.isError && (
          <p className="error" role="alert">
            {m.error.message} Check the latest status before trying again.
          </p>
        )}
        <div className="row end">
          <button disabled={m.isPending} onClick={() => ref.current?.close()}>
            Back
          </button>
          <button
            className={danger ? "danger" : "primary"}
            disabled={m.isPending || disabled}
            onClick={() => m.mutate()}
          >
            {m.isPending ? <LoaderCircle className="spin" /> : <Check />}Confirm
          </button>
        </div>
      </dialog>
    </>
  );
}
export function Pager({
  offset,
  set,
  total,
  size = 12,
}: {
  offset: number;
  set: (n: number) => void;
  total: number;
  size?: number;
}) {
  return total <= size && offset === 0 ? null : (
    <div className="row end small">
      <span>
        {offset + 1}–{Math.min(total, offset + size)} of {total}
      </span>
      <button
        aria-label="Previous page"
        disabled={!offset}
        onClick={() => set(Math.max(0, offset - size))}
      >
        <ArrowLeft />
      </button>
      <button
        aria-label="Next page"
        disabled={offset + size >= total}
        onClick={() => set(offset + size)}
      >
        <ArrowRight />
      </button>
    </div>
  );
}
export function Panel({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section className="panel">
      <div className="between">
        <h2>{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}
export function Title({
  title,
  sub,
  children,
}: {
  title: string;
  sub?: string;
  children?: ReactNode;
}) {
  return (
    <div className="between heading">
      <div>
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      <div className="row wrap">{children}</div>
    </div>
  );
}
export function Facts({ values }: { values: Record<string, ReactNode> }) {
  return (
    <dl>
      {Object.entries(values).map(([key, val]) => (
        <div key={key}>
          <dt>{key}</dt>
          <dd>{val ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}
