/** The hero artwork: a fan of documents where some lines are sealed. The sealing bars
 *  sliding on is the page's one entrance animation. */

import { motion } from "motion/react";

type Sheet = { x: number; y: number; turn: number; sealed: number[]; tone: string };

const SHEETS: Sheet[] = [
  { x: 40, y: 70, turn: -14, sealed: [0, 1, 2, 3, 4, 5], tone: "fill-shade-deep" },
  { x: 120, y: 34, turn: -3, sealed: [1, 3, 4], tone: "fill-shade-mid" },
  { x: 205, y: 58, turn: 9, sealed: [3], tone: "fill-paper" },
];

const LINES = [150, 120, 138, 96, 132, 80];

export function HeroVault() {
  return (
    <svg viewBox="0 0 440 400" aria-hidden className="h-auto w-full max-w-lg">
      <circle cx="250" cy="200" r="178" fill="none" className="stroke-crimson" strokeWidth="34" opacity="0.28" />
      <circle cx="250" cy="200" r="132" fill="none" className="stroke-ember" strokeWidth="2" strokeDasharray="3 14" opacity="0.7" />
      {/* The sheets overlap, so they fade in as one group, never one through another. */}
      <motion.g initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.5 }}>
        {SHEETS.map((sheet, index) => (
          <motion.g
            key={sheet.x}
            initial={{ x: sheet.x, y: sheet.y + 40, rotate: 0 }}
            animate={{ x: sheet.x, y: sheet.y, rotate: sheet.turn }}
            transition={{ delay: index * 0.12, duration: 0.6, ease: "easeOut" }}
          >
            <rect width="190" height="260" rx="14" className={sheet.tone} />
            <rect x="20" y="24" width="90" height="12" rx="6" className={index === 2 ? "fill-ink" : "fill-paper"} opacity={0.85} />
            {LINES.map((width, line) => (
              <g key={line}>
                <rect x="20" y={62 + line * 30} width={width} height="7" rx="3.5" className={index === 2 ? "fill-muted" : "fill-paper"} opacity={0.35} />
                {sheet.sealed.includes(line) && (
                  <motion.rect
                    x="16"
                    y={56 + line * 30}
                    height="19"
                    rx="5"
                    className={(line + index) % 2 ? "fill-ember" : "fill-crimson"}
                    initial={{ width: 0 }}
                    animate={{ width: width + 8 }}
                    transition={{ delay: 0.7 + line * 0.09 + index * 0.1, duration: 0.45, ease: "easeInOut" }}
                  />
                )}
              </g>
            ))}
          </motion.g>
        ))}
      </motion.g>
    </svg>
  );
}
