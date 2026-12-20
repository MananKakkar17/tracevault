/** What the server did to get this answer, closed until asked for. The reworded question
 *  comes from a model, so it is shown as plain text. */

import { ChevronRight } from "lucide-react";

import type { Step } from "../lib/api";

function describe(step: Step) {
  if (step.kind === "search") {
    const count = step.documents ?? 0;
    return `Read ${count} ${count === 1 ? "document" : "documents"} you are allowed to see`;
  }
  if (step.kind === "plan") return `Split your question into ${step.documents ?? 1} searches`;
  if (step.kind === "answer") return step.found ? "Found the answer in them" : "They did not answer the question";
  if (step.kind === "cleaned") {
    const count = step.documents ?? 0;
    return `Ignored text that tried to give the assistant orders, in ${count} ${count === 1 ? "document" : "documents"}`;
  }
  if (step.kind === "blocked") return "Stopped by a safety check";
  if (step.kind === "cache") return "Reused the answer to this same question, after checking you can still read it";
  return "Reworded your question and searched again";
}

export function AnswerSteps({ steps }: { steps: Step[] }) {
  return (
    <details className="group text-sm text-muted">
      <summary className="-mx-2 flex w-fit cursor-pointer list-none items-center gap-1.5 rounded-lg px-2 py-1 font-medium whitespace-nowrap hover:bg-white">
        <ChevronRight aria-hidden className="size-4 transition-transform group-open:rotate-90" />
        How this was answered
      </summary>
      <ol className="mt-2 ml-2 space-y-1.5 border-l-2 border-line pl-4">
        {steps.map((step, index) => (
          <li key={index}>
            {describe(step)}
            {/* The opening quote hangs outside, so the words line up with the line above. */}
            {step.query &&
              step.query.split("\n").map((line) => (
                <span key={line} className="block -indent-[0.45em] text-text wrap-anywhere">
                  “{line}”
                </span>
              ))}
          </li>
        ))}
      </ol>
    </details>
  );
}
