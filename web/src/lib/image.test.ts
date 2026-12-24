import { describe, expect, it } from 'vitest';
import { targetSize } from './image';

describe('targetSize', () => {
  it('shrinks a normal photo so its long side is 2,000 px', () => {
    expect(targetSize(3000, 4000)).toEqual({ width: 1500, height: 2000 });
    expect(targetSize(4000, 3000)).toEqual({ width: 2000, height: 1500 });
  });

  it('never makes a small photo bigger', () => {
    expect(targetSize(900, 1200)).toEqual({ width: 900, height: 1200 });
    expect(targetSize(300, 2400)).toEqual({ width: 300, height: 2400 });
  });

  it('keeps a long bill at least 800 px wide, up to 4,000 px long', () => {
    expect(targetSize(1500, 9000)).toEqual({ width: 667, height: 4000 });
    expect(targetSize(1200, 4800)).toEqual({ width: 800, height: 3200 });
  });

  it('treats a 2.5:1 photo as normal and anything longer as a long bill', () => {
    expect(targetSize(2000, 5000)).toEqual({ width: 800, height: 2000 });
    expect(targetSize(2000, 5200)).toEqual({ width: 800, height: 2080 });
  });
});
