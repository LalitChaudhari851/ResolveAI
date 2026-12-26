import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api, randomId, refresh } from "../api";
import { Modal, Action, toast } from "../ui/common";
import type { Order, User } from "../types";

async function encode(file: File) {
  if (file.size > 2097152) throw new Error("Choose an image up to 2 MiB.");
  const bytes = new Uint8Array(await file.arrayBuffer());
  let raw = "";
  for (let i = 0; i < bytes.length; i += 8192)
    raw += String.fromCharCode(...bytes.slice(i, i + 8192));
  return btoa(raw);
}
export function NewRequest({
  order,
  opened,
}: {
  order?: Order;
  opened?: (id: number) => void;
}) {
  const [open, show] = useState(false);
  const [key, newKey] = useState(randomId);
  const nav = useNavigate();
  const create = useMutation({
    mutationFn: async (form: FormData) => {
      const file = form.get("photo");
      const kind = String(form.get("kind") || "support");
      const data = {
        kind,
        subject: order
          ? `Damage · ` + kind + " for order #" + order.id
          : form.get("subject"),
        order_id: order?.id,
        body: form.get("body"),
        photo:
          file instanceof File && file.size ? await encode(file) : undefined,
      };
      return api<{ ticket_id: number }>(
        "/v1/tickets",
        data,
        "POST",
        undefined,
        key,
      );
    },
    onSuccess: async (r) => {
      await refresh();
      show(false);
      newKey(randomId());
      toast("Support request received");
      if (opened) opened(r.ticket_id);
      else nav("/inbox?id=" + r.ticket_id);
    },
  });
  const name = order ? "Return or replace" : "Open a ticket";
  return (
    <>
      <button
        className="primary"
        onClick={() => {
          create.reset();
          show(true);
        }}
      >
        {name}
      </button>
      {open && (
        <Modal
          title={name}
          close={() => {
            if (!create.isPending) show(false);
          }}
        >
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              create.mutate(new FormData(e.currentTarget));
            }}
          >
            {order ? (
              <label>
                Request type
                <select name="kind">
                  <option value="return">Return</option>
                  <option value="replacement">Replacement</option>
                </select>
              </label>
            ) : (
              <label>
                Subject
                <input name="subject" required maxLength={120} />
              </label>
            )}
            <label>
              Describe the issue
              <textarea name="body" required maxLength={4000} />
            </label>
            {order && (
              <>
                <label>
                  Damage photo
                  <input
                    name="photo"
                    required
                    type="file"
                    accept="image/jpeg,image/png"
                  />
                </label>
                <small>
                  JPEG or PNG · 2 MiB maximum. Use synthetic photos only. This
                  opens a review ticket. No money or shipment is issued.
                </small>
              </>
            )}
            {create.error && (
              <p role="alert" className="error">
                {create.error.message}
              </p>
            )}
            <button className="primary" disabled={create.isPending}>
              {create.isPending ? "Sending…" : "Submit ticket"}
            </button>
          </form>
        </Modal>
      )}
    </>
  );
}

export function OrderActions({ order: o }: { order: Order }) {
  return (
    <div className="stack">
      {o.status === "placed" && ["pending", "failed"].includes(o.payment) && (
        <Action
          danger
          name="Cancel order"
          text="Cancel this synthetic order? No payment or refund will be made."
          run={() => api("/v1/orders/" + o.id + "/cancel", {})}
        />
      )}
      {["paid", "partially_refunded"].includes(o.payment) && (
        <small>
          Paid orders require a refund request.{" "}
          {o.available
            ? "Use the approval flow below."
            : "Contact support if your order is not yet eligible."}
        </small>
      )}
      {o.status === "delivered" && <NewRequest order={o} />}
    </div>
  );
}

export function Photo({ id }: { id: number }) {
  const download = useMutation({
    mutationFn: async () => {
      const blob = await api<Blob>("/v1/tickets/" + id + "/photo");
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = "damage-" + id + ".jpg";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    },
  });
  return (
    <>
      <button disabled={download.isPending} onClick={() => download.mutate()}>
        Download damage photo
      </button>
      {download.error && <p role="alert">{download.error.message}</p>}
    </>
  );
}

export function EditAccount({
  user,
  close,
}: {
  user: User;
  close: () => void;
}) {
  const [email, setEmail] = useState(user.email),
    [password, setPassword] = useState("");
  const path = "/v1/admin/users/" + user.id;
  return (
    <div className="stack">
      <label>
        Account email
        <input
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          autoComplete="off"
          maxLength={254}
        />
      </label>
      <Action
        name="Update email"
        disabled={email === user.email || !email.trim()}
        text="Change email and sign this user out?"
        run={() => api(path, { email }, "PATCH")}
        done={close}
      />
      <label>
        Temporary password
        <input
          type="password"
          autoComplete="new-password"
          maxLength={128}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </label>
      <Action
        name="Reset password"
        disabled={password.length < 15}
        text="Reset this password and revoke all sessions?"
        run={() => api(path + "/reset-password", { new_password: password })}
        done={close}
      />
    </div>
  );
}
