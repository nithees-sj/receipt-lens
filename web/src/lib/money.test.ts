import { describe, expect, it } from 'vitest';
import { formatMoney, groupIndian, minorToInput, parseMoneyInput } from './money';

describe('formatMoney', () => {
  it.each([
    [0, '₹0.00'],
    [5, '₹0.05'],
    [100, '₹1.00'],
    [12345600, '₹1,23,456.00'],
    [123456789012, '₹1,23,45,67,890.12'],
    [-169800, '−₹1,698.00'],
  ])('shows %i paise as %s', (minor, expected) => {
    expect(formatMoney(minor, 'INR')).toBe(expected);
  });

  it('groups other currencies in threes and names them', () => {
    expect(formatMoney(123456789, 'USD')).toBe('USD 1,234,567.89');
    expect(formatMoney(1500, 'JPY')).toBe('JPY 1,500');
  });

  it('refuses amounts that are not whole minor units', () => {
    expect(() => formatMoney(10.5, 'INR')).toThrow(RangeError);
    expect(() => formatMoney(Number.MAX_SAFE_INTEGER + 2, 'INR')).toThrow(RangeError);
  });
});

describe('groupIndian', () => {
  it.each([
    ['1', '1'],
    ['999', '999'],
    ['1000', '1,000'],
    ['100000', '1,00,000'],
    ['10000000', '1,00,00,000'],
  ])('groups %s as %s', (digits, expected) => {
    expect(groupIndian(digits)).toBe(expected);
  });
});

describe('parseMoneyInput', () => {
  it.each([
    ['1915', 191500],
    ['1,915.5', 191550],
    ['₹ 1,23,456.00', 12345600],
    ['Rs. 45', 4500],
    ['-1698.00', -169800],
    ['−0.40', -40],
    ['0.05', 5],
  ])('reads %s as %i', (text, minor) => {
    expect(parseMoneyInput(text, 'INR')).toBe(minor);
  });

  it.each(['', 'abc', '1.234', '1.2.3', '--5', '1e3', '12a'])('rejects %s', (text) => {
    expect(parseMoneyInput(text, 'INR')).toBeNull();
  });

  it('respects currencies without decimals', () => {
    expect(parseMoneyInput('1500', 'JPY')).toBe(1500);
    expect(parseMoneyInput('15.00', 'JPY')).toBeNull();
  });

  it('round-trips through the input format', () => {
    for (const minor of [0, 5, -40, 191550, 12345600, -169800]) {
      expect(parseMoneyInput(minorToInput(minor, 'INR'), 'INR')).toBe(minor);
    }
  });
});

describe('currencies whose minor unit is not hundredths', () => {
  it('shows and reads them in their own minor units', () => {
    expect(formatMoney(1200, 'CLP')).toBe('CLP 1,200');
    expect(formatMoney(12500, 'JOD')).toBe('JOD 12.500');
    expect(formatMoney(500, 'ISK')).toBe('ISK 500');
    expect(parseMoneyInput('1200', 'CLP')).toBe(1200);
  });
});
