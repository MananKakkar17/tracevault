import { Check, Copy, FileText, RotateCcw, SendHorizontal, Square, SquarePen } from "lucide-react";
import { motion } from "motion/react";
import { type FormEvent, type KeyboardEvent, lazy, Suspense, useEffect, useRef, useState } from "react";

import { AnswerSteps } from "../components/AnswerSteps";
import { AnswerText } from "../components/AnswerText";
import { Drawer } from "../components/Drawer";
import { Notice } from "../components/Notice";
import type { AskMode, Citation, Role } from "../lib/api";
import { useMe } from "../lib/session";
import { type Turn, useChat } from "../store/chat";

// The document reader (with its Markdown library) loads the first time a source is opened.
const DocumentView = lazy(() => import("../components/DocumentView").then((m) => ({ default: m.DocumentView })));

const SUGGESTIONS: Record<Role, string[]> = {
  employee: ["How long must a password be?", "How much annual leave do I get?", "What is the L3 salary band?"],
  manager: ["What merit raise do top performers get?", "How long must a password be?", "What is the L3 salary band?"],
  admin: ["What is the L3 salary band?", "What did the penetration test find?", "How long must a password be?"],
};

export default function Ask() {
  const { data: me } = useMe();
  const { turns, busy, ask, stop, reset } = useChat();
  const [draft, setDraft] = useState("");
  const [research, setResearch] = useState(false);
  const [source, setSource] = useState<Citation | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [turns]);

  const send = (question: string, mode: AskMode = research ? "research" : "quick") => {
    if (question.trim().length < 3 || busy) return;
    setDraft("");
    void ask(question, mode);
  };
  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    send(draft);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send(draft);
    }
  };

  return (
    <div className="flex flex-1 flex-col lg:h-svh lg:flex-none">
      <title>Ask TraceVault</title>
      <header className="border-b border-line bg-white px-5 py-3.5">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-4">
          <h1 className="text-xl font-bold">Ask</h1>
          <button type="button" onClick={reset} disabled={turns.length === 0} className="btn-quiet disabled:opacity-50">
            <SquarePen aria-hidden className="size-4" />
            New chat
          </button>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-5">
        <div className="mx-auto max-w-3xl space-y-8 py-8">
          {turns.length === 0 && (
            <div className="pt-8 text-center">
              <h2 className="text-3xl font-bold">What do you need to know?</h2>
              <p className="mt-2 text-muted">Answers come only from documents you are allowed to read.</p>
              <ul className="mx-auto mt-8 max-w-lg space-y-2">
                {SUGGESTIONS[me?.role ?? "employee"].map((question) => (
                  <li key={question}>
                    <button type="button" onClick={() => send(question)} className="btn-quiet w-full justify-start py-3 font-medium">
                      {question}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {turns.map((turn) => (
            <Exchange key={turn.id} turn={turn} busy={busy} onOpen={setSource} onAgain={() => send(turn.question, turn.mode)} />
          ))}
          <div ref={end} />
        </div>
      </div>

      <form onSubmit={onSubmit} className="sticky bottom-0 border-t border-line bg-white px-5 py-4">
        <div className="mx-auto mb-3 max-w-3xl">
          <label className="flex w-fit items-center gap-2.5 text-sm font-medium">
            <input
              type="checkbox"
              checked={research}
              onChange={(event) => setResearch(event.target.checked)}
              className="size-4 accent-crimson"
            />
            Research mode
            <span className="font-normal text-muted">
              for questions with several parts. Slower, and counts as two questions.
            </span>
          </label>
        </div>
        <div className="mx-auto flex max-w-3xl items-end gap-3">
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={onKeyDown}
            rows={1}
            maxLength={500}
            placeholder="Ask about a policy, a process or a number"
            aria-label="Your question"
            className="field max-h-40 min-h-11 resize-none [field-sizing:content]"
          />
          {busy ? (
            <button type="button" onClick={stop} className="btn-quiet h-11">
              <Square aria-hidden className="size-4" />
              Stop
            </button>
          ) : (
            <button type="submit" disabled={draft.trim().length < 3} className="btn-primary h-11">
              <SendHorizontal aria-hidden className="size-4" />
              Ask
            </button>
          )}
        </div>
      </form>

      {source && (
        <Drawer title={source.title} onClose={() => setSource(null)}>
          <Suspense fallback={<p className="text-muted">Loading document</p>}>
            <DocumentView id={source.doc_id} />
          </Suspense>
        </Drawer>
      )}
    </div>
  );
}

function Exchange({
  turn,
  busy,
  onOpen,
  onAgain,
}: {
  turn: Turn;
  busy: boolean;
  onOpen: (citation: Citation) => void;
  onAgain: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const citations = turn.citations ?? [];

  const copy = async () => {
    const sources = citations.map((c) => `[${c.number}] ${c.doc_id} ${c.title}`).join("\n");
    await navigator.clipboard.writeText([turn.answer, sources].filter(Boolean).join("\n\n"));
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <motion.article initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="space-y-4">
      <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-crimson px-4 py-3 whitespace-pre-wrap wrap-anywhere text-white">
        {turn.mode === "research" && (
          <span className="mb-1 block text-xs font-semibold text-white/85">Research mode</span>
        )}
        {turn.question}
      </p>

      <div aria-live="polite" className="space-y-3">
        {turn.status === "waiting" && (
          <div className="flex items-center gap-3 text-muted">
            <span aria-hidden className="flex gap-1">
              {[0, 1, 2].map((i) => (
                <motion.span
                  key={i}
                  className="h-4 w-1.5 rounded-full bg-crimson"
                  animate={{ opacity: [0.25, 1, 0.25] }}
                  transition={{ duration: 1, repeat: Infinity, delay: i * 0.15 }}
                />
              ))}
            </span>
            Searching the documents you may read
          </div>
        )}

        {turn.status === "failed" && <Notice>{turn.problem}</Notice>}
        {turn.status === "stopped" && <p className="text-sm text-muted">You stopped this question.</p>}

        {turn.status === "done" &&
          (turn.abstained ? (
            <Notice>{turn.answer}</Notice>
          ) : (
            <div className="rounded-2xl rounded-bl-sm border border-line bg-white p-5">
              <AnswerText text={turn.answer ?? ""} citations={citations} onOpen={onOpen} />
              <ul className="mt-4 flex flex-wrap gap-2 border-t border-line pt-4">
                {citations.map((citation, index) => (
                  <motion.li
                    key={citation.number}
                    className="max-w-full"
                    initial={{ opacity: 0, scale: 0.92, y: 6 }}
                    animate={{ opacity: 1, scale: 1, y: 0 }}
                    transition={{ delay: 0.25 + index * 0.09, type: "spring", stiffness: 420, damping: 30 }}
                  >
                    <button type="button" onClick={() => onOpen(citation)} className="btn-quiet max-w-full py-1.5 font-medium">
                      <FileText aria-hidden className="size-4 shrink-0 text-crimson" />
                      <span className="font-bold tabular-nums">{citation.number}</span>
                      <span className="truncate">{citation.title}</span>
                      <span className="text-muted tabular-nums">{citation.doc_id}</span>
                    </button>
                  </motion.li>
                ))}
              </ul>
            </div>
          ))}

        {turn.status === "done" && turn.steps && turn.steps.length > 0 && <AnswerSteps steps={turn.steps} />}

        {turn.status !== "waiting" && (
          <div className="-mx-2 flex items-center gap-1 text-sm text-muted">
            {turn.status === "done" && !turn.abstained && (
              <button type="button" onClick={copy} className="btn px-2 py-1 font-medium hover:bg-white">
                {copied ? <Check aria-hidden className="size-4" /> : <Copy aria-hidden className="size-4" />}
                {copied ? "Copied" : "Copy"}
              </button>
            )}
            <button type="button" onClick={onAgain} disabled={busy} className="btn px-2 py-1 font-medium hover:bg-white">
              <RotateCcw aria-hidden className="size-4" />
              Ask again
            </button>
            {turn.seconds !== undefined && <span className="ml-auto tabular-nums">{turn.seconds.toFixed(1)} s</span>}
          </div>
        )}
      </div>
    </motion.article>
  );
}
