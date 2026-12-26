import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api, refresh, useData } from "../api";
import { Action, Badge, Data, Empty, Modal, Panel, toast } from "../ui/common";

type Article = {
  id: string;
  title: string;
  body: string;
  stage: string;
  version: number;
};
const base = "/v1/articles";
const endpoint = (a: Article) => base + "/" + a.id + "/" + a.version;

function Editor({
  item,
  close,
}: {
  item: Partial<Article>;
  close: () => void;
}) {
  const [title, setTitle] = useState(item.title || ""),
    [body, setBody] = useState(item.body || ""),
    [error, report] = useState("");
  const save = useMutation({
    mutationFn: () =>
      api(item.id ? endpoint(item as Article) + "/edit" : base, {
        title,
        body,
      }),
    onSuccess: async () => {
      await refresh();
      close();
      toast("Draft saved");
    },
  });
  return (
    <Modal title={item.id ? "New edition" : "New article"} close={close}>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <label>
          Article title
          <input
            maxLength={120}
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </label>
        <label>
          Upload text or Markdown
          <input
            type="file"
            accept=".txt,.md"
            onChange={async (e) => {
              const file = e.target.files?.[0];
              if (!file) return;
              try {
                if (file.size > 48000 || !/[.](txt|md)$/i.test(file.name))
                  throw Error();
                const text = new TextDecoder("utf-8", { fatal: true }).decode(
                  await file.arrayBuffer(),
                );
                if (
                  text.length > 12000 ||
                  text.includes(String.fromCharCode(0))
                )
                  throw Error();
                setBody(text);
                report("");
              } catch {
                report(
                  "Choose a UTF-8 .txt or .md file up to 12,000 characters.",
                );
              }
            }}
          />
        </label>
        <label>
          Article content
          <textarea
            rows={8}
            maxLength={12000}
            required
            value={body}
            onChange={(e) => {
              report("");
              setBody(e.target.value);
            }}
          />
        </label>
        <small>
          Published articles are visible to this workspace. Never add internal
          notes.
        </small>
        {(error || save.error) && (
          <p role="alert">{error || save.error?.message}</p>
        )}
        <button disabled={!!error || save.isPending} className="primary">
          Save draft
        </button>
      </form>
    </Modal>
  );
}
export function Articles({
  manage,
  search,
}: {
  manage: boolean;
  search: string;
}) {
  const [offset, page] = useState(0),
    [editing, edit] = useState<Partial<Article> | null>(null);
  const q = useData<Article[]>(
    base + "?manage=" + manage + "&offset=" + offset,
  );
  return (
    <Panel
      title="Workspace articles"
      action={manage && <button onClick={() => edit({})}>New article</button>}
    >
      <Data q={q}>
        {(items) => {
          const matches = items.filter((a) =>
            (a.title + " " + a.body)
              .toLowerCase()
              .includes(search.toLowerCase()),
          );
          return (
            <>
              {!matches.length && (
                <Empty>
                  {manage
                    ? "No matching editions"
                    : "No matching published articles"}
                </Empty>
              )}
              {matches.map((a) => (
                <details key={a.id + a.version} className="inset">
                  <summary>
                    <strong>{a.title}</strong> · v{a.version}{" "}
                    <Badge value={a.stage} />
                  </summary>
                  <p
                    style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}
                  >
                    {a.body}
                  </p>
                  {manage &&
                    ["draft", "published"].includes(a.stage) &&
                    !items.some(
                      (x) => x.id === a.id && x.version > a.version,
                    ) && (
                      <div className="row wrap">
                        <button onClick={() => edit(a)}>Edit article</button>
                        {a.stage === "draft" && (
                          <Action
                            name="Publish"
                            text="Make this edition visible throughout this workspace?"
                            run={() =>
                              api(endpoint(a) + "/publish", undefined, "POST")
                            }
                          />
                        )}
                        <Action
                          danger
                          name="Archive"
                          text="Withdraw this article and its current published edition?"
                          run={() =>
                            api(endpoint(a) + "/archive", undefined, "POST")
                          }
                        />
                      </div>
                    )}
                </details>
              ))}
              <div className="row">
                {offset > 0 && (
                  <button onClick={() => page(offset - 25)}>
                    Previous editions
                  </button>
                )}
                {items.length === 25 && (
                  <button onClick={() => page(offset + 25)}>
                    Next editions
                  </button>
                )}
              </div>
            </>
          );
        }}
      </Data>
      {editing && <Editor item={editing} close={() => edit(null)} />}
    </Panel>
  );
}
