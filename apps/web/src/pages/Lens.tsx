/** Role lens: one question, asked as several people, side by side. */

import { useMutation, useQuery } from "@tanstack/react-query";
import { Eye, Lock } from "lucide-react";
import { motion } from "motion/react";
import { type FormEvent, lazy, Suspense, useEffect, useState } from "react";

import { AccessBadge } from "../components/AccessBadge";
import { AdminOnly } from "../components/AdminOnly";
import { AnswerText } from "../components/AnswerText";
import { Drawer } from "../components/Drawer";
import { Notice } from "../components/Notice";
import { api, ApiError, type Citation, type LensPerson } from "../lib/api";
import { departmentName } from "../lib/format";
import { useMe } from "../lib/session";

const DocumentView = lazy(() => import("../components/DocumentView").then((m) => ({ default: m.DocumentView })));

export default function Lens() {
  return (
    <AdminOnly path="/role-lens">
      <Compare />
    </AdminOnly>
  );
}

function Compare() {
  const people = useQuery({ queryKey: ["people"], queryFn: api.users, staleTime: 0 });
  const { data: me } = useMe();
  const [question, setQuestion] = useState("What is the salary band for level L3?");
  const [chosen, setChosen] = useState<string[]>([]);
  const [answers, setAnswers] = useState(false);
  const [source, setSource] = useState<Citation | null>(null);

  // Start with the first employee, manager and administrator.
  useEffect(() => {
    if (!people.data || chosen.length) return;
    const live = people.data.filter((p) => p.is_active);
    const first = (role: string) =>
      (live.find((p) => p.role === role && !p.is_demo) ?? live.find((p) => p.role === role))?.user_id;
    setChosen(["employee", "manager", "admin"].map(first).filter((id): id is string => Boolean(id)));
  }, [people.data, chosen.length]);

  const compare = useMutation({ mutationFn: () => api.lens(question, chosen, answers) });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    compare.mutate();
  };
  const toggle = (id: string) =>
    setChosen((now) => (now.includes(id) ? now.filter((x) => x !== id) : now.length < 4 ? [...now, id] : now));

  return (
    <div className="p-5 lg:p-8">
      <title>Role lens in TraceVault</title>
      <h1 className="text-2xl font-bold">Role lens</h1>
      <p className="mt-1 max-w-2xl text-muted">
        Ask one question as up to four people and see which documents each would be given. Searching costs no AI
        requests.
      </p>

      <form onSubmit={submit} className="mt-6 space-y-4 rounded-xl border border-line bg-white p-5">
        <label className="block">
          <span className="mb-1.5 block text-sm font-semibold">Question</span>
          <input
            required
            minLength={3}
            maxLength={500}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            className="field"
          />
        </label>
        <fieldset>
          <legend className="mb-1.5 text-sm font-semibold">Ask as (choose 2 to 4)</legend>
          {people.isPending && <p className="text-muted">Loading people</p>}
          <div className="flex flex-wrap gap-2">
            {people.data
              ?.filter((p) => p.is_active)
              .map((p) => (
                <button
                  key={p.user_id}
                  type="button"
                  aria-pressed={chosen.includes(p.user_id)}
                  onClick={() => toggle(p.user_id)}
                  className={chosen.includes(p.user_id) ? "btn bg-ink text-paper" : "btn-quiet"}
                >
                  {p.display_name}
                  <span className="font-medium capitalize opacity-75">{p.role}</span>
                </button>
              ))}
          </div>
        </fieldset>
        <label className="flex items-start gap-3 text-sm">
          <input
            type="checkbox"
            disabled={me?.is_demo}
            checked={answers && !me?.is_demo}
            onChange={(e) => setAnswers(e.target.checked)}
            className="mt-1 size-4 accent-crimson"
          />
          <span>
            Also ask the AI for each person&apos;s answer.{" "}
            {me?.is_demo
              ? "Switched off in the read-only demo."
              : `This uses ${chosen.length} of the free daily AI requests.`}
          </span>
        </label>
        <button type="submit" disabled={compare.isPending || chosen.length < 2} className="btn-primary">
          <Eye aria-hidden className="size-4" />
          {compare.isPending ? "Comparing" : "Compare"}
        </button>
      </form>

      <div className="mt-6">
        {compare.error && (
          <Notice>{compare.error instanceof ApiError ? compare.error.message : "Something went wrong. Try again."}</Notice>
        )}
        {compare.data && <Columns people={compare.data} onOpen={setSource} />}
      </div>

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

function Columns({ people, onOpen }: { people: LensPerson[]; onOpen: (c: Citation) => void }) {
  // Every document any of them would get. Someone who would not get one sees it as sealed.
  const all = new Map<string, { title: string; level: LensPerson["documents"][number]["access_level"] }>();
  for (const person of people)
    for (const d of person.documents) if (!all.has(d.doc_id)) all.set(d.doc_id, { title: d.title, level: d.access_level });
  const order = [...all.keys()];
  const columns = people.length > 3 ? "lg:grid-cols-2 xl:grid-cols-4" : people.length > 2 ? "lg:grid-cols-3" : "lg:grid-cols-2";

  return (
    <div className={`grid gap-4 ${columns}`}>
      {people.map(({ user, documents, answer, problem }, column) => {
        const mine = new Set(documents.map((d) => d.doc_id));
        return (
          <motion.section
            key={user.user_id}
            aria-label={user.display_name}
            className="min-w-0 rounded-xl border border-line bg-white p-5"
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: column * 0.1, duration: 0.35, ease: "easeOut" }}
          >
            <h2 className="text-lg font-semibold">{user.display_name}</h2>
            <p className="text-sm text-muted capitalize">
              {user.role}, {departmentName(user.department)}
            </p>
            <p className="mt-4 text-sm font-semibold">
              Would be given {documents.length} {documents.length === 1 ? "document" : "documents"}
            </p>
            <ul className="mt-2 space-y-2">
              {order.map((id, row) => {
                const delay = column * 0.1 + 0.15 + row * 0.05;
                return mine.has(id) ? (
                  <motion.li
                    key={id}
                    initial={{ opacity: 0, x: -10 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ delay, duration: 0.3, ease: "easeOut" }}
                    className="flex items-center justify-between gap-2 rounded-lg border border-line px-3 py-2 text-sm">
                    <span className="min-w-0 wrap-anywhere">
                      <span className="font-semibold">{all.get(id)!.title}</span>{" "}
                      <span className="text-muted tabular-nums">{id}</span>
                    </span>
                    <AccessBadge level={all.get(id)!.level} />
                  </motion.li>
                ) : (
                  <motion.li
                    key={id}
                    initial={{ opacity: 0, x: -10 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ delay, duration: 0.3, ease: "easeOut" }}
                    className="flex items-center gap-2 rounded-lg bg-ink px-3 py-2 text-sm text-paper"
                  >
                    <motion.span
                      aria-hidden
                      initial={{ rotate: -35, scale: 1.3 }}
                      animate={{ rotate: 0, scale: 1 }}
                      transition={{ delay: delay + 0.2, type: "spring", stiffness: 500, damping: 14 }}
                      className="flex"
                    >
                      <Lock aria-hidden className="size-4 shrink-0 text-ember" />
                    </motion.span>
                    <span>
                      Sealed
                      <span className="sr-only">
                        : {id} is not available to {user.display_name}
                      </span>
                    </span>
                  </motion.li>
                );
              })}
            </ul>
            {problem && (
              <div className="mt-4">
                <Notice>{problem}</Notice>
              </div>
            )}
            {answer && (
              <div className="mt-4 border-t border-line pt-4">
                {answer.abstained ? (
                  <Notice>{answer.text}</Notice>
                ) : (
                  <AnswerText text={answer.text} citations={answer.citations} onOpen={onOpen} />
                )}
              </div>
            )}
          </motion.section>
        );
      })}
    </div>
  );
}
