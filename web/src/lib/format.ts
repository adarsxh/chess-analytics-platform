/** Number and date formatting shared by every page (one locale: en-US). */
export const count = (n: number) => n.toLocaleString("en-US");

export const percent = (value: string | number | null | undefined, digits = 1) =>
  value === null || value === undefined ? "–" : `${Number(value).toFixed(digits)}%`;

export const decimal = (value: string | number | null | undefined, digits = 2) =>
  value === null || value === undefined ? "–" : Number(value).toFixed(digits);

const MONTH = new Intl.DateTimeFormat("en-US", { month: "short", year: "numeric", timeZone: "UTC" });
const DAY = new Intl.DateTimeFormat("en-US", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

export const monthYear = (isoDay: string) => MONTH.format(new Date(`${isoDay}T00:00:00Z`));
export const dayMonthYear = (isoDay: string) => DAY.format(new Date(`${isoDay}T00:00:00Z`));
