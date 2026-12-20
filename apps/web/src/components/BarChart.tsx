/** Horizontal bars for comparing a few values. Built for reading, not decoration:
 *  one baseline, thin bars with a rounded tip, one number at each tip, a legend when there
 *  are two series, a hover and keyboard tooltip, and the same numbers in a table. */

import { motion, useReducedMotion } from "motion/react";
import { useState } from "react";

export type Series = { name: string; tone: "now" | "before" };
export type Row = { label: string; values: (number | null)[] };

const FILL = { now: "bg-crimson", before: "bg-context" } as const;

export function BarChart({
  title,
  series,
  rows,
  format,
}: {
  title: string;
  series: Series[];
  rows: Row[];
  format: (value: number) => string;
}) {
  const [tip, setTip] = useState<string | null>(null);
  const still = useReducedMotion();
  return (
    <figure className="min-w-0">
      <figcaption className="text-sm font-semibold">{title}</figcaption>
      {series.length > 1 && (
        <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted">
          {series.map((s) => (
            <li key={s.name} className="flex items-center gap-2">
              <span aria-hidden className={`size-2.5 rounded-sm ${FILL[s.tone]}`} />
              {s.name}
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3 space-y-4" onPointerLeave={() => setTip(null)}>
        {rows.map((row, rowIndex) => (
          <div key={row.label} className="grid gap-1.5 sm:grid-cols-[11rem_1fr] sm:items-center sm:gap-4">
            <p className="text-sm wrap-anywhere">{row.label}</p>
            <div className="space-y-0.5">
              {series.map((s, i) => {
                const value = row.values[i];
                if (value === null || value === undefined) return null;
                const text = `${row.label}, ${s.name}: ${format(value)}`;
                return (
                  <div key={s.name} className="flex items-center gap-2">
                    <div className="h-3 min-w-0 flex-1">
                      <motion.div
                        tabIndex={0}
                        role="img"
                        aria-label={text}
                        onPointerEnter={() => setTip(text)}
                        onFocus={() => setTip(text)}
                        onBlur={() => setTip(null)}
                        className={`h-3 rounded-r-[4px] transition-[filter] hover:brightness-110 focus-visible:brightness-110 ${FILL[s.tone]}`}
                        initial={{ width: still ? undefined : 0 }}
                        animate={{ width: `${Math.max(value, 0.004) * 100}%` }}
                        transition={{
                          duration: still ? 0 : 0.7,
                          delay: still ? 0 : rowIndex * 0.08 + i * 0.07,
                          ease: [0.22, 1, 0.36, 1],
                        }}
                      />
                    </div>
                    <span className="w-14 shrink-0 text-sm font-semibold tabular-nums">{format(value)}</span>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>
      <p aria-live="polite" className="mt-2 min-h-5 text-sm text-muted">
        {tip}
      </p>
      <details className="mt-1 text-sm">
        <summary className="w-fit cursor-pointer rounded-lg py-1 font-medium whitespace-nowrap text-muted">
          View as a table
        </summary>
        <table className="mt-2 w-full text-left">
          <thead>
            <tr className="border-b border-line">
              <th className="py-1.5 pr-4 font-semibold">
                <span className="sr-only">Measure</span>
              </th>
              {series.map((s) => (
                <th key={s.name} className="py-1.5 pr-4 font-semibold">
                  {s.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label} className="border-b border-line">
                <td className="py-1.5 pr-4">{row.label}</td>
                {row.values.map((v, i) => (
                  <td key={i} className="py-1.5 pr-4 tabular-nums">
                    {v === null ? "" : format(v)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
