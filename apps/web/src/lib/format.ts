export const departmentName = (d: string) => (d === "hr" ? "HR" : d.charAt(0).toUpperCase() + d.slice(1));

export const percent = (value: number) => `${Math.round(value * 100)}%`;
