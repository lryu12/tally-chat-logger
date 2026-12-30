const DASH = "–";

const pad = (n: number) => String(n).padStart(2, "0");

/** 1660 -> "27:40", 3930 -> "1:05:30". Rounds first, so 59.6 s carries into the minute
 *  ("1:00") and never reads "0:60". */
export function formatClock(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return DASH;
  const total = Math.round(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  return hours > 0 ? `${hours}:${pad(minutes)}:${pad(secs)}` : `${minutes}:${pad(secs)}`;
}

/** Seconds per kilometre as a clock, or a dash when there is no pace. */
export function formatPace(secondsPerKm: number | null | undefined): string {
  return secondsPerKm == null ? DASH : formatClock(secondsPerKm);
}

/** 5000 -> "5.0", 32100 -> "32.1". */
export function formatKm(meters: number, digits = 1): string {
  return (meters / 1000).toFixed(digits);
}

/** Time spent, in the words a person uses: "45m", "1h 05m". */
export function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return DASH;
  const totalMinutes = Math.round(seconds / 60);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return hours > 0 ? `${hours}h ${pad(minutes)}m` : `${minutes}m`;
}

/** "4.2%" for a size of change; the direction is said in words next to it. */
export function formatPercent(value: number, digits = 1): string {
  return `${Math.abs(value).toFixed(digits)}%`;
}

/** "+4.2%" or "−1.0%" (a real minus sign); zero has neither. */
export function formatSignedPercent(value: number, digits = 1): string {
  const text = Math.abs(value).toFixed(digits);
  if (Number(text) === 0) return `${text}%`;
  return `${value > 0 ? "+" : "−"}${text}%`;
}

/** Good morning, afternoon, or evening for `now` in the given IANA time zone. */
export function greeting(now: Date, timeZone: string): string {
  const hour = Number(
    new Intl.DateTimeFormat("en-US", { hour: "numeric", hourCycle: "h23", timeZone }).format(now),
  );
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-12-21" -> "Dec 21". The date is read as written, never shifted by a time zone. */
export function formatShortDate(iso: string): string {
  const [, month, day] = iso.split("-").map(Number);
  const name = MONTHS[(month ?? 0) - 1];
  return name && day ? `${name} ${day}` : DASH;
}
