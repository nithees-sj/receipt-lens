/**
 * Money is always a whole number of minor units (paise for rupees). These
 * helpers never divide or multiply amounts, so no floating point rounding can
 * creep in: they only move digits around as text.
 */

const MINUS = '−';
// Currencies whose minor unit is not hundredths (ISO 4217). The API keeps the same table in
// api/src/receipt_lens/money.py, and a test there fails if the two differ.
const DECIMALS: Readonly<Record<string, number>> = {
  BIF: 0,
  CLP: 0,
  DJF: 0,
  GNF: 0,
  ISK: 0,
  JPY: 0,
  KMF: 0,
  KRW: 0,
  PYG: 0,
  RWF: 0,
  UGX: 0,
  UYI: 0,
  VND: 0,
  VUV: 0,
  XAF: 0,
  XOF: 0,
  XPF: 0,
  BHD: 3,
  IQD: 3,
  JOD: 3,
  KWD: 3,
  LYD: 3,
  OMR: 3,
  TND: 3,
};

export function decimalsFor(currency: string): number {
  return DECIMALS[currency] ?? 2;
}

function assertSafe(minor: number): void {
  if (!Number.isSafeInteger(minor)) {
    throw new RangeError(`Money must be a whole number of minor units, got ${String(minor)}`);
  }
}

/** Group digits Indian style: 1,23,45,678. */
export function groupIndian(digits: string): string {
  if (digits.length <= 3) return digits;
  const tail = digits.slice(-3);
  let head = digits.slice(0, -3);
  const groups: string[] = [];
  while (head.length > 2) {
    groups.unshift(head.slice(-2));
    head = head.slice(0, -2);
  }
  if (head) groups.unshift(head);
  return `${groups.join(',')},${tail}`;
}

/** Group digits in threes: 12,345,678. */
export function groupThousands(digits: string): string {
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

function splitMinor(minor: number, decimals: number): { whole: string; fraction: string } {
  const digits = String(Math.abs(minor)).padStart(decimals + 1, '0');
  if (decimals === 0) return { whole: digits, fraction: '' };
  return { whole: digits.slice(0, -decimals), fraction: digits.slice(-decimals) };
}

/** Format an amount for display, for example ₹1,23,456.00 or USD 114.50. */
export function formatMoney(minor: number, currency: string): string {
  assertSafe(minor);
  const decimals = decimalsFor(currency);
  const { whole, fraction } = splitMinor(minor, decimals);
  const sign = minor < 0 ? MINUS : '';
  const number = fraction ? `.${fraction}` : '';
  if (currency === 'INR') return `${sign}₹${groupIndian(whole)}${number}`;
  return `${sign}${currency} ${groupThousands(whole)}${number}`;
}

/** Plain digits for an input field, with no symbol or grouping: -1698.00. */
export function minorToInput(minor: number, currency: string): string {
  assertSafe(minor);
  const decimals = decimalsFor(currency);
  const { whole, fraction } = splitMinor(minor, decimals);
  return `${minor < 0 ? '-' : ''}${whole}${fraction ? `.${fraction}` : ''}`;
}

/**
 * Read an amount a person typed. Accepts commas, a leading currency sign and a
 * leading minus. Returns null when the text is not a clean amount, for example
 * when it has more decimal places than the currency allows.
 */
export function parseMoneyInput(text: string, currency: string): number | null {
  const decimals = decimalsFor(currency);
  const cleaned = text
    .trim()
    .replace(/^(₹|rs\.?|inr)\s*/i, '')
    .replaceAll(',', '');
  const pattern =
    decimals === 0
      ? /^(-|−)?(\d+)$/
      : new RegExp(`^(-|−)?(\\d+)(?:\\.(\\d{1,${String(decimals)}}))?$`);
  const match = pattern.exec(cleaned);
  if (!match) return null;
  const [, sign, whole = '', fraction = ''] = match;
  const minor = Number(`${whole}${fraction.padEnd(decimals, '0')}`);
  if (!Number.isSafeInteger(minor)) return null;
  return sign ? -minor : minor;
}
