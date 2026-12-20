import { PasswordForm } from "../components/PasswordForm";
import { departmentName } from "../lib/format";
import { useMe } from "../lib/session";

export default function Account() {
  const { data: me } = useMe();
  return (
    <div className="p-5 lg:p-8">
      <title>Your account in TraceVault</title>
      <h1 className="text-2xl font-bold">Your account</h1>
      {me && (
        <p className="mt-1 text-muted capitalize">
          {me.display_name}, {me.role}, {departmentName(me.department)}
        </p>
      )}
      <h2 className="mt-8 mb-4 text-lg font-semibold">Change password</h2>
      {me?.is_demo ? (
        <p className="max-w-md rounded-lg border border-line bg-white px-4 py-3 text-sm">
          Demo accounts share one password, so it cannot be changed. If it could, the next visitor would be locked
          out.
        </p>
      ) : (
        <PasswordForm />
      )}
    </div>
  );
}
