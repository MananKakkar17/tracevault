import type { ReactNode } from "react";

import { allowed, FEATURES } from "../lib/nav";
import { useMe } from "../lib/session";
import { Upcoming } from "../pages/Upcoming";

/** Shows a page to administrators and the lock screen to everyone else. The server checks too. */
export function AdminOnly({ path, children }: { path: string; children: ReactNode }) {
  const { data: me } = useMe();
  const feature = FEATURES.find((f) => f.path === path)!;
  if (me && !allowed(me.role, feature)) return <Upcoming feature={feature} />;
  return children;
}
