import { useQueryClient } from "@tanstack/react-query";
import { useQuery } from "@tanstack/react-query";
import { motion } from "motion/react";
import { useActionState, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";

import { Logo } from "../components/Logo";
import { Notice } from "../components/Notice";
import { ServerStatus } from "../components/ServerStatus";
import { api, ApiError } from "../lib/api";
import { forgetUser, meKey, useMe } from "../lib/session";

const ROLES = [
  { name: "Employee", sees: "Company-wide documents and those of their own department." },
  { name: "Manager", sees: "Also the manager-only documents of their own department." },
  { name: "Administrator", sees: "Everything, and the screens for people, audit log and checks." },
];

export default function SignIn() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const { data: me } = useMe();
  const demo = useQuery({ queryKey: ["demo"], queryFn: api.demo, staleTime: 5 * 60_000 });
  const info = demo.data?.enabled ? demo.data : null;
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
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
          {info ? (
            <>
              <h2 className="text-2xl font-bold">Try it as one of three people</h2>
              <p className="mt-2 text-paper/70">Each is allowed to read different documents. Choose one to fill in the form.</p>
              <ul className="mt-6 space-y-2.5">
                {info.people.map((person, index) => (
                  <motion.li
                    key={person.username}
                    initial={{ opacity: 0, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: 0.1 + index * 0.1, duration: 0.4, ease: "easeOut" }}
                  >
                    <button
                      type="button"
                      aria-pressed={username === person.username}
                      onClick={() => {
                        setUsername(person.username);
                        setPassword(info.password);
                        passwordRef.current?.focus();
                      }}
                      className={`w-full rounded-xl border px-4 py-3 text-left transition-colors ${
                        username === person.username ? "border-ember bg-ink-soft" : "border-white/15 hover:border-white/40"
                      }`}
                    >
                      <span className="font-semibold">{person.name}</span>
                      <span className="ml-2 text-sm text-paper/75">{person.job}</span>
                      <span className="mt-0.5 block text-sm text-paper/70">{person.sees}</span>
                    </button>
                  </motion.li>
                ))}
              </ul>
              <div className="mt-6 rounded-xl bg-white/5 px-4 py-3 text-sm text-paper/80">
                <p className="font-semibold text-paper">Why demo accounts cannot change their password</p>
                <p className="mt-1">
                  Every visitor shares these three accounts and the same password. If one visitor could change it,
                  the next one would be locked out. So demo accounts are read-only: no password change, no adding or
                  editing people, no clearing the log. Each can ask {info.daily_questions} questions a day. Please do
                  not type anything private: the demo administrator can read the questions.
                </p>
              </div>
            </>
          ) : (
            <>
              <h2 className="text-2xl font-bold">What you see depends on who you are</h2>
              <p className="mt-2 text-paper/70">
                Access is by invitation. An administrator creates your account and gives you a temporary password.
              </p>
              <ul className="mt-6 space-y-2.5">
                {ROLES.map((role, index) => (
                  <motion.li
                    key={role.name}
                    initial={{ opacity: 0, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: 0.15 + index * 0.1, duration: 0.4, ease: "easeOut" }}
                    className="rounded-xl border border-white/15 px-4 py-3"
                  >
                    <span className="font-semibold">{role.name}</span>
                    <span className="mt-0.5 block text-sm text-paper/70">{role.sees}</span>
                  </motion.li>
                ))}
              </ul>
            </>
          )}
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
              value={password}
              onChange={(event) => setPassword(event.target.value)}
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
