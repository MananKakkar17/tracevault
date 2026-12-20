/** People: add employees, change their role and department, deactivate, reset passwords. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, KeyRound, UserPlus } from "lucide-react";
import { motion } from "motion/react";
import { type FormEvent, useState } from "react";

import { AdminOnly } from "../components/AdminOnly";
import { Notice } from "../components/Notice";
import { api, ApiError, DEPARTMENTS, type Person, ROLES, type Role } from "../lib/api";
import { departmentName, duration } from "../lib/format";
import { useMe } from "../lib/session";

type Secret = { name: string; password: string; why: string };

const problem = (error: unknown) => (error instanceof ApiError ? error.message : "Something went wrong. Try again.");
const roleName = (role: string) => role.charAt(0).toUpperCase() + role.slice(1);

export default function Admin() {
  return (
    <AdminOnly path="/admin">
      <People />
    </AdminOnly>
  );
}

function People() {
  const client = useQueryClient();
  const { data: me } = useMe();
  const people = useQuery({ queryKey: ["people"], queryFn: api.users, staleTime: 0 });
  const [secret, setSecret] = useState<Secret | null>(null);
  const refresh = () => client.invalidateQueries({ queryKey: ["people"] });

  return (
    <div className="p-5 lg:p-8">
      <title>Admin in TraceVault</title>
      <h1 className="text-2xl font-bold">Admin</h1>
      <p className="mt-1 max-w-2xl text-muted">
        Add people, change what they can read by changing their role and department, and reset passwords. Documents stay
        under version control, so access to a document changes in its file, not here.
      </p>

      {me?.is_demo && (
        <p role="note" className="mt-6 max-w-2xl rounded-lg border border-line bg-white px-4 py-3 text-sm">
          You are using the read-only demo, so you can look at everything here, but adding, changing and resetting
          are switched off. That keeps the demo working for the next visitor.
        </p>
      )}
      <AddPerson
        locked={Boolean(me?.is_demo)}
        onAdded={(added) => {
          setSecret(added);
          void refresh();
        }}
      />
      {secret && <Password secret={secret} onClose={() => setSecret(null)} />}

      <h2 className="mt-10 mb-3 text-lg font-semibold">People</h2>
      {people.error && <Notice>{people.error.message}</Notice>}
      {people.isPending && <p className="text-muted">Loading people</p>}
      {people.data && (
        <ul className="divide-y divide-line rounded-xl border border-line bg-white">
          {people.data.map((person) => (
            <Row
              key={person.user_id}
              person={person}
              you={person.user_id === me?.user_id}
              locked={Boolean(me?.is_demo) || Boolean(person.is_demo)}
              onChanged={refresh}
              onReset={(password) =>
                setSecret({ name: person.display_name, password, why: "Their old password no longer works." })
              }
            />
          ))}
        </ul>
      )}

      <System />
    </div>
  );
}

function System() {
  const system = useQuery({ queryKey: ["system"], queryFn: api.system, staleTime: 0 });
  const s = system.data;
  const facts: [string, string][] = s
    ? [
        ["Running for", duration(s.uptime_seconds)],
        ["Requests", s.requests.toLocaleString()],
        ["Server errors", s.server_errors.toLocaleString()],
        ["Questions", s.questions.toLocaleString()],
        ["Nine in ten questions answered within", s.question_p95_seconds ? `${s.question_p95_seconds} s` : "no data yet"],
        ["Memory in use", s.memory_mb ? `${s.memory_mb} MB` : "not reported here"],
      ]
    : [];
  return (
    <section aria-labelledby="system-heading" className="mt-10">
      <h2 id="system-heading" className="mb-1 text-lg font-semibold">
        System
      </h2>
      <p className="mb-3 max-w-2xl text-sm text-muted">
        Counted since the server last started. Server errors should stay at zero.
      </p>
      {system.error && <Notice>{system.error.message}</Notice>}
      {s && (
        <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {facts.map(([name, value]) => (
            <div key={name} className="rounded-xl border border-line bg-white px-4 py-3">
              <dt className="text-sm text-muted">{name}</dt>
              <dd className="mt-0.5 text-xl font-bold">{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}

function AddPerson({ onAdded, locked }: { onAdded: (secret: Secret) => void; locked: boolean }) {
  const [form, setForm] = useState({ user_id: "", display_name: "", role: "employee" as Role, department: "engineering" });
  const add = useMutation({
    mutationFn: () => api.addUser(form),
    onSuccess: ({ user, temporary_password }) => {
      onAdded({
        name: user.display_name,
        password: temporary_password,
        why: "They will be asked to choose their own password the first time they sign in.",
      });
      setForm({ ...form, user_id: "", display_name: "" });
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate();
  };

  return (
    <form onSubmit={submit} className="mt-8 rounded-xl border border-line bg-white p-5">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <UserPlus aria-hidden className="size-5 text-crimson" />
        Add employee
      </h2>
      {add.error && (
        <div className="mt-3">
          <Notice>{problem(add.error)}</Notice>
        </div>
      )}
      <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <label className="block">
          <span className="mb-1.5 block text-sm font-semibold">Username</span>
          <input
            required
            value={form.user_id}
            onChange={(e) => setForm({ ...form, user_id: e.target.value.toLowerCase() })}
            pattern="[a-z][a-z0-9_]{2,31}"
            title="3 to 32 characters: lower-case letters, numbers and underscores, starting with a letter"
            autoComplete="off"
            className="field"
          />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-sm font-semibold">Name</span>
          <input
            required
            maxLength={60}
            value={form.display_name}
            onChange={(e) => setForm({ ...form, display_name: e.target.value })}
            autoComplete="off"
            className="field"
          />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-sm font-semibold">Role</span>
          <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })} className="field">
            {ROLES.map((role) => (
              <option key={role} value={role}>
                {roleName(role)}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="mb-1.5 block text-sm font-semibold">Department</span>
          <select value={form.department} onChange={(e) => setForm({ ...form, department: e.target.value })} className="field">
            {DEPARTMENTS.map((d) => (
              <option key={d} value={d}>
                {departmentName(d)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <button type="submit" disabled={add.isPending || locked} className="btn-primary mt-5">
        {add.isPending ? "Adding" : "Add employee"}
      </button>
    </form>
  );
}

function Password({ secret, onClose }: { secret: Secret; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(secret.password);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <motion.div
      role="status"
      initial={{ opacity: 0, y: -10, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ type: "spring", stiffness: 380, damping: 28 }}
      className="mt-4 rounded-xl border-2 border-ember bg-white p-5"
    >
      <p className="font-semibold">Temporary password for {secret.name}</p>
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <code className="rounded-lg bg-paper px-3 py-2 text-base font-semibold wrap-anywhere">{secret.password}</code>
        <button type="button" onClick={copy} className="btn-quiet">
          {copied ? <Check aria-hidden className="size-4" /> : <Copy aria-hidden className="size-4" />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <p className="mt-3 text-sm text-muted">This is shown only once and is not stored anywhere readable. {secret.why}</p>
      <button type="button" onClick={onClose} className="btn mt-3 px-0 font-semibold underline underline-offset-4">
        I have noted it
      </button>
    </motion.div>
  );
}

function Row({
  person,
  you,
  locked,
  onChanged,
  onReset,
}: {
  person: Person;
  you: boolean;
  locked: boolean;
  onChanged: () => void;
  onReset: (password: string) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const change = useMutation({
    mutationFn: (body: Parameters<typeof api.changeUser>[1]) => api.changeUser(person.user_id, body),
    onSuccess: onChanged,
  });
  const reset = useMutation({
    mutationFn: () => api.resetPassword(person.user_id),
    onSuccess: ({ temporary_password }) => {
      setConfirming(false);
      onReset(temporary_password);
      onChanged();
    },
  });
  const error = change.error ?? reset.error;
  const status = !person.is_active
    ? "Deactivated, cannot sign in"
    : person.must_change_password
      ? "Has not chosen a password yet"
      : "Active";

  return (
    <li className="grid items-center gap-x-4 gap-y-3 px-4 py-3 text-sm lg:grid-cols-[1fr_9rem_9rem_auto]">
      <div className="min-w-0">
        <p className="font-semibold wrap-anywhere">
          {person.display_name} <span className="font-medium text-muted">{person.user_id}</span>
          {you && <span className="ml-2 rounded-full bg-paper px-2 py-0.5 text-xs font-semibold">You</span>}
        </p>
        <p className="text-muted">{person.is_demo ? "Demo account, set by the server" : status}</p>
      </div>
      <select
        aria-label={`Role of ${person.display_name}`}
        value={person.role}
        disabled={you || locked || change.isPending}
        onChange={(e) => change.mutate({ role: e.target.value as Role })}
        className="field"
      >
        {ROLES.map((role) => (
          <option key={role} value={role}>
            {roleName(role)}
          </option>
        ))}
      </select>
      <select
        aria-label={`Department of ${person.display_name}`}
        value={person.department}
        disabled={you || locked || change.isPending}
        onChange={(e) => change.mutate({ department: e.target.value })}
        className="field"
      >
        {DEPARTMENTS.map((d) => (
          <option key={d} value={d}>
            {departmentName(d)}
          </option>
        ))}
      </select>
      {you ? (
        <p className="text-muted lg:text-right">Ask another administrator to change you.</p>
      ) : (
        <div className="flex flex-wrap gap-2 lg:justify-end">
          <button
            type="button"
            disabled={change.isPending || locked}
            onClick={() => change.mutate({ is_active: !person.is_active })}
            className="btn-quiet"
          >
            {person.is_active ? "Deactivate" : "Reactivate"}
          </button>
          {confirming ? (
            <>
              <button type="button" disabled={reset.isPending} onClick={() => reset.mutate()} className="btn-primary">
                <KeyRound aria-hidden className="size-4" />
                Confirm reset
              </button>
              <button type="button" onClick={() => setConfirming(false)} className="btn-quiet">
                Cancel
              </button>
            </>
          ) : (
            <button type="button" disabled={locked} onClick={() => setConfirming(true)} className="btn-quiet disabled:opacity-50">
              Reset password
            </button>
          )}
        </div>
      )}
      {error && (
        <div className="lg:col-span-4">
          <Notice>{problem(error)}</Notice>
        </div>
      )}
    </li>
  );
}
