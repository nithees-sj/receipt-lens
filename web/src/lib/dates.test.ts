import { describe, expect, it } from 'vitest';
import {
  addDays,
  addMonths,
  formatDayHeading,
  formatDayMonth,
  formatMoment,
  formatMonth,
  formatShortDate,
  todayInIndia,
} from './dates';

describe('todayInIndia', () => {
  it('rolls over at midnight in India, not in UTC', () => {
    expect(todayInIndia(new Date('2026-12-24T18:29:00Z'))).toBe('2026-12-24');
    expect(todayInIndia(new Date('2026-12-24T18:31:00Z'))).toBe('2026-12-25');
  });
});

describe('formatDayHeading', () => {
  const today = '2026-12-24';
  it.each([
    ['2026-12-24', 'Today'],
    ['2026-12-23', 'Yesterday'],
    ['2026-12-21', 'Monday 21 December'],
    ['2025-03-03', 'Monday 3 March 2025'],
  ])('names %s as %s', (iso, expected) => {
    expect(formatDayHeading(iso, today).replace(',', '')).toBe(expected);
  });

  it('knows yesterday across a year boundary', () => {
    expect(formatDayHeading('2026-12-31', '2027-01-01')).toBe('Yesterday');
  });
});

describe('short formats', () => {
  it('formats a calendar date without shifting it', () => {
    expect(formatShortDate('2026-04-03')).toBe('3 Apr 2026');
    expect(formatDayMonth('2026-12-03')).toBe('3 December');
    expect(formatMonth('2026-12')).toBe('December 2026');
  });

  it('formats a timestamp in India time', () => {
    expect(formatMoment('2026-12-24T16:12:00Z').toLowerCase()).toBe('24 dec, 9:42 pm');
  });
});

describe('date arithmetic', () => {
  it('moves across month and year ends', () => {
    expect(addDays('2026-02-28', 1)).toBe('2026-03-01');
    expect(addMonths('2026-12', 1)).toBe('2027-01');
    expect(addMonths('2026-01', -1)).toBe('2025-12');
  });

  it('rejects text that is not a date', () => {
    expect(() => addDays('nope', 1)).toThrow(RangeError);
  });
});

describe('years before 100', () => {
  it('are not moved into the 1900s', () => {
    expect(addDays('0026-01-05', 1)).toBe('0026-01-06');
  });
});
