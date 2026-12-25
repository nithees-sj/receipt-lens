/**
 * Bill dates are calendar days ("2026-12-21") with no time zone. They are
 * turned into UTC midnight only so Intl can name the weekday and month; they are
 * never shifted. "Today" is always today in India, where the daily limits reset.
 */

const INDIA = 'Asia/Kolkata';

function utcDate(iso: string): Date {
  const [year, month, day] = iso.split('-').map(Number);
  if (year === undefined || month === undefined || day === undefined) {
    throw new RangeError(`Not a calendar date: ${iso}`);
  }
  // setUTCFullYear, not Date.UTC: Date.UTC moves years 0 to 99 into the 1900s.
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  return date;
}

export function todayInIndia(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: INDIA }).format(now);
}

export function addDays(iso: string, days: number): string {
  const date = utcDate(iso);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** "Today", "Yesterday", "Monday, 21 December", or with the year when it differs. */
export function formatDayHeading(iso: string, today: string = todayInIndia()): string {
  if (iso === today) return 'Today';
  if (iso === addDays(today, -1)) return 'Yesterday';
  const sameYear = iso.slice(0, 4) === today.slice(0, 4);
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: 'UTC',
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    ...(sameYear ? {} : { year: 'numeric' }),
  }).format(utcDate(iso));
}

/** "21 Dec 2026". */
export function formatShortDate(iso: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: 'UTC',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(utcDate(iso));
}

/** "3 December", as used in "You already added this bill on 3 December". */
export function formatDayMonth(iso: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: 'UTC',
    day: 'numeric',
    month: 'long',
  }).format(utcDate(iso));
}

/** "December 2026" for "2026-12". */
export function formatMonth(month: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: 'UTC',
    month: 'long',
    year: 'numeric',
  }).format(utcDate(`${month}-01`));
}

/** "2026-11" for ("2026-12", -1). */
export function addMonths(month: string, count: number): string {
  const date = utcDate(`${month}-01`);
  date.setUTCMonth(date.getUTCMonth() + count);
  return date.toISOString().slice(0, 7);
}

/** "24 Dec, 9:42 pm" in India time, for timestamps such as when guest data is deleted. */
export function formatMoment(timestamp: string): string {
  return new Intl.DateTimeFormat('en-IN', {
    timeZone: INDIA,
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  }).format(new Date(timestamp));
}
