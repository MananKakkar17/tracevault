import { FileCheck2, type LucideIcon, ShieldOff, SquareAsterisk } from "lucide-react";
import { Link } from "react-router";

import { HeroVault } from "../components/HeroVault";
import { Logo } from "../components/Logo";
import { PersonaDemo } from "../components/PersonaDemo";

const REPOSITORY = "https://github.com/MananKakkar17/treacevault";

const PROMISES: { icon: LucideIcon; title: string; text: string }[] = [
  {
    icon: SquareAsterisk,
    title: "Sealed before search",
    text: "Your role and department are part of the search itself. A document you may not read is never a candidate, so no clever prompt can pull it out.",
  },
  {
    icon: FileCheck2,
    title: "Every answer shows its source",
    text: "Each statement is numbered to the document it came from. Open it and check the wording yourself.",
  },
  {
    icon: ShieldOff,
    title: "It says when it does not know",
    text: "If nothing you can read answers the question, you are told so. An answer without a source is never shown.",
  },
];

// A real sequence, so the numbers carry information.
const STEPS = [
  ["You ask", "Signed in as yourself. Attempts to give the AI orders are blocked, and everything is logged."],
  ["The vault filters", "Only current documents you are allowed to read can be searched."],
  ["The model reads", "The best matches go to the model. If they do not answer, it rewords and searches once more."],
  ["The answer is checked", "Citations must point to those documents, or the answer is withheld."],
];

const MEASURED = [
  ["98%", "of 48 answerable test questions found the right document in the top five"],
  ["0", "restricted or outdated documents returned across 58 test questions"],
  ["12 of 12", "end-to-end checks passed, including planted prompt injections"],
];

export default function Landing() {
  return (
    <div>
      <title>TraceVault: answers you are allowed to see</title>

      <div className="on-dark overflow-hidden bg-ink text-paper">
        <header className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-5">
          <Logo />
          <nav aria-label="Site" className="flex items-center gap-5 text-sm font-medium">
            <a href="#how" className="hidden text-paper/75 hover:text-paper sm:inline">
              How it works
            </a>
            <a href={REPOSITORY} className="hidden text-paper/75 hover:text-paper sm:inline">
              GitHub
            </a>
            <Link to="/signin" className="btn border border-white/25 hover:border-white/60">
              Sign in
            </Link>
          </nav>
        </header>

        <div className="mx-auto grid max-w-6xl items-center gap-8 px-5 pt-8 pb-32 lg:grid-cols-[1.15fr_1fr] lg:pt-12">
          <div>
            <h1 className="text-4xl leading-[1.05] font-extrabold sm:text-6xl">
              Ask your company anything. See only what is yours.
            </h1>
            <p className="mt-6 max-w-xl text-lg text-paper/75">
              TraceVault answers from your company's documents and cites every answer. What you are not allowed to read
              never reaches the AI.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/signin" className="btn-primary px-6 py-3 text-base">
                Try the demo
              </Link>
              <a href="#how" className="btn border border-white/25 px-6 py-3 text-base hover:border-white/60">
                See how it works
              </a>
            </div>
          </div>
          <div className="flex justify-center">
            <HeroVault />
          </div>
        </div>
      </div>

      <section aria-label="Example" className="mx-auto -mt-20 max-w-6xl px-5">
        <PersonaDemo />
      </section>

      <section aria-label="What it does" className="mx-auto grid max-w-6xl gap-10 px-5 py-20 md:grid-cols-3">
        {PROMISES.map(({ icon: Icon, title, text }) => (
          <div key={title}>
            <Icon aria-hidden className="size-9 text-crimson" strokeWidth={1.6} />
            <h2 className="mt-4 text-xl font-bold">{title}</h2>
            <p className="mt-2 leading-relaxed text-muted">{text}</p>
          </div>
        ))}
      </section>

      <section id="how" className="scroll-mt-4 bg-white py-20">
        <div className="mx-auto max-w-6xl px-5">
          <h2 className="text-3xl font-bold">How a question travels</h2>
          <ol className="mt-10 grid gap-px overflow-hidden rounded-2xl bg-line md:grid-cols-4">
            {STEPS.map(([title, text], index) => (
              <li key={title} className="bg-paper p-6">
                <span className="font-display text-3xl font-bold text-crimson">{index + 1}</span>
                <h3 className="mt-3 font-semibold">{title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-muted">{text}</p>
              </li>
            ))}
          </ol>

          <h2 className="mt-20 text-3xl font-bold">What has been measured</h2>
          <p className="mt-2 max-w-2xl text-muted">
            These come from a small fictional company with 49 documents. They show the system behaves as designed, not how
            it would score on your data.
          </p>
          <dl className="mt-8 divide-y divide-line border-y border-line">
            {MEASURED.map(([value, meaning]) => (
              <div key={meaning} className="flex flex-wrap items-baseline gap-x-8 gap-y-1 py-4">
                <dt className="w-32 font-display text-2xl font-bold tabular-nums">{value}</dt>
                <dd className="flex-1 text-muted">{meaning}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <footer className="on-dark bg-ink py-10 text-sm text-paper/70">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5">
          <Logo className="text-paper" />
          <p>All company data shown here is fictional.</p>
          <a href={REPOSITORY} className="underline underline-offset-4 hover:text-paper">
            Source code on GitHub
          </a>
        </div>
      </footer>
    </div>
  );
}
