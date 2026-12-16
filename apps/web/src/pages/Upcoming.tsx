import { Lock } from "lucide-react";

import { Notice } from "../components/Notice";
import { allowed, type Feature } from "../lib/nav";
import { useMe } from "../lib/session";

/** A feature that is on the menu but not built yet, or not open to this role. */
export function Upcoming({ feature }: { feature: Feature }) {
  const { data: me } = useMe();
  const locked = me ? !allowed(me.role, feature) : true;
  const Icon = locked ? Lock : feature.icon;
  return (
    <div className="mx-auto w-full max-w-lg px-5 py-20">
      <title>{`${feature.label} in TraceVault`}</title>
      <Icon aria-hidden className="size-10 text-crimson" strokeWidth={1.5} />
      <h1 className="mt-4 text-3xl font-bold">{feature.label}</h1>
      <p className="mt-2 text-muted">{feature.about}</p>
      <div className="mt-6">
        {locked ? (
          <Notice>Your role does not have access to this. It is for administrators.</Notice>
        ) : (
          <p className="rounded-lg border border-line bg-white px-4 py-3 text-sm">
            This is not built yet. It arrives in phase {feature.phase} of the project.
          </p>
        )}
      </div>
    </div>
  );
}
