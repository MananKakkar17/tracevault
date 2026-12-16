export function Logo({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2.5 font-display text-xl font-bold ${className}`}>
      <svg viewBox="0 0 24 24" aria-hidden className="size-6">
        <rect x="2" y="3" width="20" height="4.5" rx="2" fill="#d81e4a" />
        <rect x="2" y="10" width="13" height="4.5" rx="2" fill="#fb923c" />
        <rect x="2" y="17" width="17" height="4.5" rx="2" fill="currentColor" />
      </svg>
      TraceVault
    </span>
  );
}
