/** The model's answer, shown as plain text with citation buttons. It is deliberately not
 *  rendered as HTML or Markdown: model output is untrusted, and a link or image in it
 *  could be used to send data elsewhere. */

import type { Citation } from "../lib/api";

export function AnswerText({
  text,
  citations,
  onOpen,
}: {
  text: string;
  citations: Citation[];
  onOpen: (citation: Citation) => void;
}) {
  const parts = text
    .replace(/\*\*/g, "")
    .replace(/[ \t]+(?=\[\d+\])/g, "") // keep the number against its sentence
    .split(/(\[\d+\])/);
  return (
    <p className="leading-relaxed whitespace-pre-wrap wrap-anywhere">
      {parts.map((part, index) => {
        const match = /^\[(\d+)\]$/.exec(part);
        const citation = match && citations.find((c) => c.number === Number(match[1]));
        if (!citation) return part;
        return (
          <button
            key={index}
            type="button"
            onClick={() => onOpen(citation)}
            aria-label={`Source ${citation.number}: ${citation.title}`}
            className="ml-0.5 inline-flex min-w-5 justify-center rounded-md bg-crimson/10 px-1.5 align-baseline text-xs font-bold text-crimson-deep tabular-nums hover:bg-crimson hover:text-white"
          >
            {citation.number}
          </button>
        );
      })}
    </p>
  );
}
