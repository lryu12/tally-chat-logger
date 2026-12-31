/** The browser's own IANA zone ("America/Vancouver"), or null if it will not say. Kept
 *  apart from the sync hook so tests can say where the browser is. */
export function browserTimeZone(): string | null {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || null;
  } catch {
    return null;
  }
}
