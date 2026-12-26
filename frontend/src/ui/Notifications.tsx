import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Bell, CircleCheck, Clock3, ArrowUpRight, CircleX } from "lucide-react";
import { api, useData } from "../api";
import { Modal, Data, time, Empty } from "./common";

const kinds = {
  APPROVED: ["Refund approved", CircleCheck],
  REJECTED: ["Refund declined", CircleX],
  EXPIRED: ["Request expired", Clock3],
  ESCALATED: ["Ticket escalated", ArrowUpRight],
} as const;
type Notice = {
  kind: keyof typeof kinds;
  id: string;
  approval?: string;
  ticket?: number;
  read: boolean;
  date: string;
};
export default function Notifications() {
  const [open, show] = useState(false);
  const list = useData<Notice[]>("/v1/notifications", 30000);
  const navigate = useNavigate();
  const mark = useMutation({
    mutationFn: (item: Notice) =>
      api("/v1/notifications/" + item.id + "/read", {}),
    onSuccess: (_, item) => {
      void list.refetch();
      show(false);
      navigate(
        item.ticket
          ? "/inbox?id=" + item.ticket
          : "/approvals?id=" + item.approval,
      );
    },
  });
  const count = list.data?.filter((x) => !x.read).length || 0;
  return (
    <>
      <button
        className="icon notices"
        aria-label={`Notifications, ${count} unread`}
        aria-haspopup="dialog"
        onClick={() => {
          show(true);
          void list.refetch();
        }}
      >
        <Bell />
        {!!count && <i />}
      </button>
      {open && (
        <Modal title="Notifications" close={() => show(false)}>
          <p className="muted">
            Recent reviews and escalations · {count} unread
          </p>
          {mark.isError && (
            <p role="alert">Could not open this update. Please try again.</p>
          )}
          <Data q={list}>
            {(items) =>
              items.length ? (
                <div className="stack">
                  {items.map((item) => {
                    const [name, Icon] = kinds[item.kind];
                    return (
                      <button
                        key={item.id}
                        className="notice"
                        disabled={mark.isPending}
                        onClick={() => mark.mutate(item)}
                      >
                        <Icon />
                        <span>
                          {name} ·{" "}
                          {item.ticket
                            ? "#" + item.ticket
                            : item.approval?.slice(0, 8)}
                          <small>{time(item.date)}</small>
                        </span>
                        {!item.read && <b>New</b>}
                      </button>
                    );
                  })}
                </div>
              ) : (
                <Empty>No updates yet</Empty>
              )
            }
          </Data>
        </Modal>
      )}
    </>
  );
}
