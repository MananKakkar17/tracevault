import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { type KeyboardEvent, useDeferredValue, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";

import { api, type Role } from "../lib/api";
import { allowed, FEATURES } from "../lib/nav";

type Item = { key: string; label: string; hint: string; to: string };

/** Ctrl+K: jump to a page or open a document you may read. */
export function CommandPalette({ role, onClose }: { role: Role; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const needle = useDeferredValue(query).trim().toLowerCase();
  const documents = useQuery({ queryKey: ["documents"], queryFn: api.documents });

  useEffect(() => {
    ref.current?.showModal?.();
  }, []);

  const pages: Item[] = FEATURES.filter((f) => allowed(role, f)).map((f) => ({
    key: f.path,
    label: f.label,
    hint: "Page",
    to: f.path,
  }));
  const docs: Item[] = (documents.data ?? []).map((d) => ({
    key: d.doc_id,
    label: d.title,
    hint: d.doc_id,
    to: `/documents/${d.doc_id}`,
  }));
  const items = [...pages, ...docs]
    .filter((item) => `${item.label} ${item.hint}`.toLowerCase().includes(needle))
    .slice(0, 8);

  const open = (item: Item | undefined) => {
    if (!item) return;
    onClose();
    navigate(item.to);
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((index) => (items.length ? (index + step + items.length) % items.length : 0));
    } else if (event.key === "Enter") {
      event.preventDefault();
      open(items[active]);
    }
  };

  return (
    <dialog
      ref={ref}
      aria-label="Search"
      onClose={onClose}
      onClick={(event) => event.target === ref.current && onClose()}
      className="mt-[12vh] w-[min(34rem,92vw)] rounded-xl border border-line bg-white p-0 text-text shadow-overlay"
    >
      <div className="flex items-center gap-3 border-b border-line px-4">
        <Search aria-hidden className="size-4.5 text-muted" />
        <input
          autoFocus
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
          }}
          onKeyDown={onKeyDown}
          placeholder="Search pages and documents"
          aria-label="Search pages and documents"
          className="my-1 w-full rounded-md bg-transparent px-1 py-2.5"
        />
      </div>
      <ul className="max-h-80 overflow-y-auto p-2">
        {items.map((item, index) => (
          <li key={item.key}>
            <button
              type="button"
              onClick={() => open(item)}
              onMouseEnter={() => setActive(index)}
              aria-current={index === active}
              className={`flex w-full justify-between gap-4 rounded-lg px-3 py-2.5 text-left text-sm ${
                index === active ? "bg-crimson/10" : ""
              }`}
            >
              <span>{item.label}</span>
              <span className="text-muted tabular-nums">{item.hint}</span>
            </button>
          </li>
        ))}
        {items.length === 0 && (
          <li className="px-3 py-4 text-sm text-muted">
            {documents.isPending ? "Loading documents" : "Nothing matches that."}
          </li>
        )}
      </ul>
    </dialog>
  );
}
