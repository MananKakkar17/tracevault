import { Logo } from "../components/Logo";
import { PasswordForm } from "../components/PasswordForm";
import { useSignOut } from "../lib/session";

/** The only screen someone sees until they replace the password an administrator gave them. */
export function ChoosePassword({ name }: { name: string }) {
  const signOut = useSignOut();
  return (
    <main className="flex min-h-svh flex-col items-center gap-8 p-6 pt-16">
      <title>Choose a password for TraceVault</title>
      <Logo />
      <div className="w-full max-w-sm">
        <h1 className="text-3xl font-bold">Welcome, {name}</h1>
        <p className="mt-2 mb-6 text-muted">
          Your administrator gave you a temporary password. Choose your own before you continue.
        </p>
        <PasswordForm />
        <button type="button" onClick={() => signOut.mutate()} className="btn mt-4 w-full text-muted">
          Sign out
        </button>
      </div>
    </main>
  );
}
