import { useQuery } from "@tanstack/react-query";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { api } from "../lib/api";
import { AccessBadge } from "./AccessBadge";
import { Notice } from "./Notice";

/** One document. Raw HTML in the text is skipped, and links and images are shown as plain
 *  text, so a planted document cannot make the browser contact another website. */
export function DocumentView({ id }: { id: string }) {
  const { data, error, isPending } = useQuery({ queryKey: ["document", id], queryFn: () => api.document(id) });

  if (isPending) {
    return (
      <div className="space-y-3" aria-busy="true" aria-label="Loading document">
        {[70, 95, 88, 92, 60].map((width) => (
          <div key={width} className="h-4 animate-pulse rounded bg-line" style={{ width: `${width}%` }} />
        ))}
      </div>
    );
  }
  if (error) return <Notice>{error.message}</Notice>;

  return (
    <article>
      <div className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line pb-4 text-sm text-muted">
        <span className="font-semibold text-text tabular-nums">{data.doc_id}</span>
        <span>Version {data.version}</span>
        <span>Effective {data.effective_date}</span>
        <AccessBadge level={data.access_level} />
      </div>
      <div className="doc">
        <Markdown
          remarkPlugins={[remarkGfm]}
          skipHtml
          components={{
            a: ({ children }) => <span>{children}</span>,
            img: ({ alt }) => <span>{alt}</span>,
          }}
        >
          {data.text}
        </Markdown>
      </div>
    </article>
  );
}
