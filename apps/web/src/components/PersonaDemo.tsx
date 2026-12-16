/** An example of permission-aware answering, using the fictional demo company. It is
 *  illustrative (no server call), and matches what the real app returns. */

import { Lock, LockOpen } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";

const DOCUMENTS = [
  { id: "HR-005", title: "Compensation Overview" },
  { id: "HR-006", title: "Manager Compensation Guide" },
  { id: "HR-007", title: "Salary Bands 2026" },
];

const PEOPLE = [
  { name: "Asha", job: "Engineer", opens: ["HR-005"] },
  { name: "Neha", job: "HR manager", opens: ["HR-005", "HR-006"] },
  { name: "Dev", job: "Administrator", opens: ["HR-005", "HR-006", "HR-007"] },
];

export function PersonaDemo() {
  const [index, setIndex] = useState(0);
  const person = PEOPLE[index];
  const knows = person.opens.includes("HR-007");

  return (
    <div className="rounded-2xl bg-white p-6 text-text shadow-[0_24px_60px_-24px_rgb(26_11_18/0.45)] sm:p-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h2 className="text-xl font-bold">One question, three people</h2>
        <div role="group" aria-label="Ask as" className="flex gap-1 rounded-lg bg-paper p-1">
          {PEOPLE.map((p, i) => (
            <button
              key={p.name}
              type="button"
              aria-pressed={i === index}
              onClick={() => setIndex(i)}
              className={`rounded-md px-3 py-1.5 text-sm font-semibold ${
                i === index ? "bg-ink text-paper" : "text-muted hover:text-text"
              }`}
            >
              {p.name}
              <span className="ml-1.5 hidden font-normal opacity-75 sm:inline">{p.job}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="mt-6 grid gap-6 md:grid-cols-[1.2fr_1fr]">
        <div>
          <p className="ml-auto w-fit rounded-2xl rounded-br-sm bg-crimson px-4 py-2.5 text-sm text-white">
            What is the salary band for level L3?
          </p>
          <div className="mt-3 min-h-24" aria-live="polite">
            <AnimatePresence mode="wait">
              <motion.p
                key={person.name}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.2 }}
                className={`w-fit max-w-md rounded-2xl rounded-bl-sm px-4 py-2.5 text-sm ${
                  knows ? "bg-paper" : "bg-warn-bg text-warn"
                }`}
              >
                {knows
                  ? "The band for level L3 is 14 to 18 LPA. [HR-007]"
                  : "I could not find this in the documents you have access to."}
              </motion.p>
            </AnimatePresence>
          </div>
        </div>

        <ul className="space-y-2">
          {DOCUMENTS.map((doc) => {
            const open = person.opens.includes(doc.id);
            const Icon = open ? LockOpen : Lock;
            return (
              <li
                key={doc.id}
                className={`flex items-center gap-3 rounded-lg border px-3.5 py-2.5 text-sm transition-colors ${
                  open ? "border-line bg-white" : "border-transparent bg-ink text-paper"
                }`}
              >
                <Icon aria-hidden className={`size-4 ${open ? "text-crimson" : "text-ember"}`} />
                <span className="flex-1">{open ? doc.title : "Sealed document"}</span>
                <span className="sr-only">{open ? "readable" : "not readable"}</span>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
