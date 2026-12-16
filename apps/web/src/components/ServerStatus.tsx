import { useQuery } from "@tanstack/react-query";

import { api } from "../lib/api";

/** A free server sleeps when idle, so say what is happening instead of looking broken. */
export function ServerStatus() {
  const { isSuccess, isError } = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    refetchInterval: (query) => (query.state.status === "success" ? 60_000 : 5_000),
  });
  const label = isSuccess ? "Server online" : isError ? "Server unreachable" : "Server waking up";
  const dot = isSuccess ? "bg-emerald-400" : isError ? "bg-amber-400" : "animate-pulse bg-amber-300";
  return (
    <span role="status" className="flex items-center gap-2 text-xs">
      <span aria-hidden className={`size-2 rounded-full ${dot}`} />
      {label}
    </span>
  );
}
