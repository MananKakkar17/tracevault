export const departmentName = (d: string) => (d === "hr" ? "HR" : d.charAt(0).toUpperCase() + d.slice(1));

export const percent = (value: number) => `${Math.round(value * 100)}%`;

/** 93 seconds -> "1 min", 4000 -> "1 h 6 min": enough to see whether it just restarted. */
export function duration(seconds: number): string {
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours} h ${minutes % 60} min`;
  return `${Math.floor(hours / 24)} days`;
}
