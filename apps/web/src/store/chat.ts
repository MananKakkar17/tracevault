/** The conversation, kept while moving between pages. It lives only in memory: nothing is
 *  written to browser storage, and signing out empties it. */

import { create } from "zustand";

import { api, ApiError, type AskMode, type Citation, type Step } from "../lib/api";

export type Turn = {
  id: number;
  question: string;
  mode: AskMode;
  status: "waiting" | "done" | "failed" | "stopped";
  answer?: string;
  abstained?: boolean;
  citations?: Citation[];
  steps?: Step[];
  problem?: string;
  seconds?: number;
};

type ChatState = {
  turns: Turn[];
  busy: boolean;
  ask: (question: string, mode?: AskMode) => Promise<void>;
  stop: () => void;
  reset: () => void;
};

let nextId = 1;
let running: AbortController | null = null;

export const useChat = create<ChatState>((set, get) => {
  const update = (id: number, change: Partial<Turn>) =>
    set((state) => ({ turns: state.turns.map((t) => (t.id === id ? { ...t, ...change } : t)) }));

  return {
    turns: [],
    busy: false,

    ask: async (question, mode = "quick") => {
      const text = question.trim();
      if (text.length < 3 || get().busy) return;
      const id = nextId++;
      const controller = new AbortController();
      running = controller;
      const started = performance.now();
      set((state) => ({ busy: true, turns: [...state.turns, { id, question: text, mode, status: "waiting" }] }));
      try {
        const reply = await api.ask(text, controller.signal, mode);
        update(id, {
          status: "done",
          answer: reply.answer,
          abstained: reply.abstained,
          citations: reply.citations,
          steps: reply.steps,
          seconds: (performance.now() - started) / 1000,
        });
      } catch (error) {
        if (controller.signal.aborted) update(id, { status: "stopped" });
        else {
          update(id, {
            status: "failed",
            problem: error instanceof ApiError ? error.message : "Something went wrong. Try again.",
          });
        }
      } finally {
        // A newer question (or a sign-out) may have taken over in the meantime.
        if (running === controller) {
          running = null;
          set({ busy: false });
        }
      }
    },

    stop: () => running?.abort(),

    reset: () => {
      running?.abort();
      running = null;
      set({ turns: [], busy: false });
    },
  };
});
