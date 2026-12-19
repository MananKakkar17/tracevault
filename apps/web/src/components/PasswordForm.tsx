import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";

import { api, ApiError } from "../lib/api";
import { meKey } from "../lib/session";
import { Notice } from "./Notice";

const FIELDS = [
  ["current", "Current password", "current-password"],
  ["next", "New password", "new-password"],
  ["again", "New password again", "new-password"],
] as const;

/** Choose a new password. Used on first sign-in, and from the account page.
 *  A failed try keeps what was typed, so a typo does not mean starting over. */
export function PasswordForm({ onDone }: { onDone?: () => void }) {
  const client = useQueryClient();
  const [values, setValues] = useState({ current: "", next: "", again: "" });
  const [mismatch, setMismatch] = useState(false);

  const change = useMutation({
    mutationFn: () => api.changePassword(values.current, values.next),
    onSuccess: (me) => {
      setValues({ current: "", next: "", again: "" });
      client.setQueryData(meKey, me);
      onDone?.();
    },
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const different = values.next !== values.again;
    setMismatch(different);
    if (!different) change.mutate();
  };
  const problem = mismatch
    ? "The two new passwords are not the same."
    : change.error
      ? change.error instanceof ApiError
        ? change.error.message
        : "Something went wrong. Try again."
      : null;

  return (
    <form onSubmit={submit} className="w-full max-w-sm space-y-5">
      {problem && <Notice>{problem}</Notice>}
      {change.isSuccess && (
        <p role="status" className="rounded-lg bg-paper px-4 py-3 text-sm font-medium">
          Your password was changed.
        </p>
      )}
      {FIELDS.map(([name, label, complete]) => (
        <label key={name} className="block">
          <span className="mb-1.5 block text-sm font-semibold">{label}</span>
          <input
            type="password"
            required
            maxLength={128}
            autoComplete={complete}
            value={values[name]}
            onChange={(e) => setValues({ ...values, [name]: e.target.value })}
            className="field"
          />
        </label>
      ))}
      <p className="text-sm text-muted">Use at least 12 characters. A few random words work well.</p>
      <button type="submit" disabled={change.isPending} className="btn-primary w-full py-3">
        {change.isPending ? "Saving" : "Change password"}
      </button>
    </form>
  );
}
