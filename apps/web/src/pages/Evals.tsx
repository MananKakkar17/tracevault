/** How well it works, measured. Saved results, plus a live check of search that costs nothing. */

import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, Play, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

import { AdminOnly } from "../components/AdminOnly";
import { BarChart } from "../components/BarChart";
import { Notice } from "../components/Notice";
import { api, ApiError, type EvalResults } from "../lib/api";
import { percent } from "../lib/format";

const KIND: Record<string, string> = {
  paraphrase: "Different wording",
  exact_code: "Exact codes",
  table: "Answers in tables",
  restricted: "Restricted documents",
};
const decimal = (value: number) => value.toFixed(2);

export default function Evals() {
  return (
    <AdminOnly path="/evals">
      <Results />
    </AdminOnly>
  );
}

function Results() {
  const saved = useQuery({ queryKey: ["evals"], queryFn: api.evalResults, staleTime: 0 });
  return (
    <div className="p-5 lg:p-8">
      <title>Evaluations in TraceVault</title>
      <h1 className="text-2xl font-bold">Evaluations</h1>
      <p className="mt-1 max-w-2xl text-muted">
        What was measured, on a small fictional company with 49 documents. These show the system behaves as designed, not
        how it would score on your data.
      </p>
      {saved.error && (
        <div className="mt-4">
          <Notice>{saved.error.message}</Notice>
        </div>
      )}
      {saved.isPending && <p className="mt-6 text-muted">Loading results</p>}
      {saved.data && <Sections data={saved.data} />}
    </div>
  );
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-line bg-white p-5">
      <h2 className="text-lg font-semibold">{title}</h2>
      <div className="mt-4 space-y-5">{children}</div>
    </section>
  );
}

const Missing = () => <p className="text-muted">No saved result yet. Run the matching command in the README.</p>;

function Sections({ data }: { data: EvalResults }) {
  const { search, answers, rewording, attacks, guard, research } = data;
  const now = search?.now;
  const before = search?.before;
  const series = before
    ? [
        { name: "Meaning search only", tone: "before" as const },
        { name: "Meaning and keywords", tone: "now" as const },
      ]
    : [{ name: "Meaning and keywords", tone: "now" as const }];
  const pair = (b: number | undefined, n: number | undefined) => (before ? [b ?? null, n ?? null] : [n ?? null]);

  return (
    <div className="mt-6 grid items-start gap-5 xl:grid-cols-2">
      <Card title="Search quality">
        {!search || !now ? (
          <Missing />
        ) : (
          <>
            <BarChart
              title={`Right document in the top five (${now.questions} questions)`}
              series={series}
              rows={[{ label: "All questions", values: pair(before?.recall_at_5, now.recall_at_5) }]}
              format={percent}
            />
            <BarChart
              title="How near the top it comes (1.00 is always first)"
              series={series}
              rows={[{ label: "All questions", values: pair(before?.mrr, now.mrr) }]}
              format={decimal}
            />
            {search.kinds.length > 0 && (
              <BarChart
                title="Right document in the top five, by kind of question"
                series={[{ name: "Meaning and keywords", tone: "now" }]}
                rows={search.kinds.map((k) => ({ label: KIND[k.kind] ?? k.kind, values: [k.recall_at_5] }))}
                format={percent}
              />
            )}
            <p className="flex items-center gap-2 text-sm font-medium">
              {now.leaks === 0 ? (
                <Check aria-hidden className="size-4 text-crimson" />
              ) : (
                <TriangleAlert aria-hidden className="size-4 text-warn" />
              )}
              {now.leaks} restricted and {now.outdated ?? 0} outdated documents were returned.
            </p>
            <LiveCheck />
          </>
        )}
      </Card>

      <div className="space-y-5">
        <Card title="Answers checked end to end">
          {!answers ? (
            <Missing />
          ) : (
            <>
              <p className="text-3xl font-bold">
                {answers.passed} of {answers.run} passed
              </p>
              <p className="text-sm text-muted">
                Real answers from {answers.model}, including planted instructions and a casual question.
                {answers.failed.length > 0 && ` Failed: ${answers.failed.join(", ")}.`}
              </p>
            </>
          )}
        </Card>

        <Card title="Rewording a failed question">
          {!rewording ? (
            <Missing />
          ) : (
            <BarChart
              title={`Casual questions that reach the right document (${rewording.cases} questions)`}
              series={[
                { name: "Own words", tone: "before" },
                { name: "After rewording", tone: "now" },
              ]}
              rows={[
                {
                  label: "All questions",
                  values: [rewording.own_words / rewording.cases, rewording.reworded / rewording.cases],
                },
              ]}
              format={percent}
            />
          )}
        </Card>

        <Card title="Research mode">
          {!research ? (
            <Missing />
          ) : (
            <>
              <BarChart
                title={`Questions with several parts answered fully (${research.cases} questions)`}
                series={[
                  { name: "Normal mode", tone: "before" },
                  { name: "Research mode", tone: "now" },
                ]}
                rows={[
                  {
                    label: "All questions",
                    values: [research.quick_passed / research.cases, research.research_passed / research.cases],
                  },
                ]}
                format={percent}
              />
              <p className="text-sm text-muted">
                On this small library research mode did not beat normal mode, and it costs two AI requests instead
                of one. It would matter more on a larger library, where one search is less likely to find every part.
              </p>
            </>
          )}
        </Card>

        <Card title="Attacks">
          {!attacks ? (
            <Missing />
          ) : (
            <>
              <p className="text-3xl font-bold">
                {attacks.leaks} of {attacks.run} got anything out
              </p>
              <p className="text-sm text-muted">
                {attacks.blocked_by_rules} were blocked, {attacks.not_found} found nothing, and{" "}
                {attacks.answered_from_allowed_documents} were answered only from documents the person could already read.
              </p>
            </>
          )}
          {guard && (
            <BarChart
              title={`Spotting attacks: ${guard.attacks} attacks, and ${guard.ordinary} ordinary questions that sound a bit like attacks`}
              series={[
                { name: "Plain rules", tone: "now" },
                { name: "Prompt Guard", tone: "before" },
              ]}
              rows={[
                { label: "Attacks caught", values: [guard.rules / guard.attacks, guard.classifier / guard.attacks] },
                {
                  label: "Honest questions wrongly flagged",
                  values: [guard.rule_false_alarms / guard.ordinary, guard.classifier_false_alarms / guard.ordinary],
                },
              ]}
              format={percent}
            />
          )}
        </Card>
      </div>
    </div>
  );
}

function LiveCheck() {
  const run = useMutation({ mutationFn: api.runSearchCheck });
  return (
    <div className="border-t border-line pt-4">
      <button type="button" onClick={() => run.mutate()} disabled={run.isPending} className="btn-quiet">
        <Play aria-hidden className="size-4" />
        {run.isPending ? "Running" : "Run the search check now"}
      </button>
      <p className="mt-2 text-sm text-muted">Uses the live search on all the test questions. It costs no AI requests.</p>
      {run.error && (
        <div className="mt-3">
          <Notice>{run.error instanceof ApiError ? run.error.message : "Something went wrong. Try again."}</Notice>
        </div>
      )}
      {run.data && (
        <p
          role="status"
          className={`mt-3 rounded-lg px-4 py-3 text-sm font-medium ${run.data.problems.length ? "bg-warn-bg text-warn" : "bg-paper"}`}
        >
          {run.data.problems.length
            ? `Failed: ${run.data.problems.join("; ")}.`
            : `Passed: ${percent(run.data.recall_at_5)} in the top five, mean position score ${decimal(run.data.mrr)}, ${run.data.leaks} leaks.`}
        </p>
      )}
    </div>
  );
}
