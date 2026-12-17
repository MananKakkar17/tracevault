import { useQueryClient } from "@tanstack/react-query";
import { useActionState, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";

import { Logo } from "../components/Logo";
import { Notice } from "../components/Notice";
import { ServerStatus } from "../components/ServerStatus";
import { api, ApiError } from "../lib/api";
import { forgetUser, meKey, useMe } from "../lib/session";

const DEMO_PEOPLE = [
  { username: "asha", name: "Asha", job: "Engineer", sees: "Company-wide and engineering documents" },
  { username: "neha", name: "Neha", job: "HR manager", sees: "Also HR and manager documents" },
  { username: "dev", name: "Dev", job: "Administrator", sees: "Everything, including restricted files" },
];

export default function SignIn() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const { data: me } = useMe();
  const [username, setUsername] = useState("");
  const passwordRef = useRef<HTMLInputElement>(null);
  const from = (location.state as { from?: string } | null)?.from ?? "/ask";

  const [problem, signIn, pending] = useActionState(async (_previous: string | null, form: FormData) => {
    try {
      const user = await api.login(String(form.get("username")), String(form.get("password")));
      forgetUser(client); // nothing from a previous person survives
      client.setQueryData(meKey, user);
      navigate(from, { replace: true });
      return null;
    } catch (error) {
      return error instanceof ApiError ? error.message : "Something went wrong. Try again.";
    }
  }, null);

  if (me) return <Navigate to={from} replace />;

  return (
    <div className="grid min-h-svh lg:grid-cols-[1fr_1.1fr]">
      <title>Sign in to TraceVault</title>

      <div className="on-dark flex flex-col gap-8 bg-ink p-6 text-paper lg:p-12">
        <Link to="/">
          <Logo />
        </Link>
        <div className="my-auto">
          <h2 className="text-2xl font-bold">Pick a demo person</h2>
          <p className="mt-2 text-paper/70">Each one is allowed to read different documents.</p>
          <ul className="mt-6 space-y-2.5">
            {DEMO_PEOPLE.map((person) => (
              <li key={person.username}>
                <button
                  type="button"
                  aria-pressed={username === person.username}
                  onClick={() => {
                    setUsername(person.username);
                    passwordRef.current?.focus();
                  }}
                  className={`w-full rounded-xl border px-4 py-3 text-left transition-colors ${
                    username === person.username
                      ? "border-ember bg-ink-soft"
                      : "border-white/15 hover:border-white/40"
                  }`}
                >
                  <span className="font-semibold">{person.name}</span>
                  <span className="ml-2 text-sm text-paper/75">{person.job}</span>
                  <span className="mt-0.5 block text-sm text-paper/70">{person.sees}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
        <ServerStatus />
      </div>

      <main className="flex items-center justify-center p-6">
        <form action={signIn} className="w-full max-w-sm space-y-5">
          <h1 className="text-3xl font-bold">Sign in</h1>
          {problem && <Notice>{problem}</Notice>}
          <label className="block">
            <span className="mb-1.5 block text-sm font-semibold">Username</span>
            <input
              name="username"
              required
              maxLength={64}
              autoComplete="username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              className="field"
            />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-sm font-semibold">Password</span>
            <input
              ref={passwordRef}
              name="password"
              type="password"
              required
              maxLength={128}
              autoComplete="current-password"
              className="field"
            />
          </label>
          <button type="submit" disabled={pending} className="btn-primary w-full py-3">
            {pending ? "Signing in" : "Sign in"}
          </button>
          {import.meta.env.DEV && (
            <p className="text-sm text-muted">
              Local demo: the passwords are in your <code>.env</code> file.
            </p>
          )}
        </form>
      </main>
    </div>
  );
}
