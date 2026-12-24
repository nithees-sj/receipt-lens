import { describe, expect, it } from 'vitest';
import type { BillState } from '../api/types';
import { isUnfinished, STATE_ORDER, STATES } from './states';

describe('bill states', () => {
  it('uses yellow only while a bill is in progress and pink only when it needs a person', () => {
    const byColour = (colour: string): BillState[] =>
      STATE_ORDER.filter((state) => STATES[state].paper === colour);
    expect(byColour('yellow').sort()).toEqual(['reading', 'uploading', 'waiting']);
    expect(byColour('pink').sort()).toEqual(['failed', 'needs_check']);
  });

  it('treats only yellow states as unfinished, so polling stops when none are left', () => {
    for (const state of STATE_ORDER) {
      expect(isUnfinished(state)).toBe(STATES[state].paper === 'yellow');
    }
  });

  it('lists every state once', () => {
    expect(new Set(STATE_ORDER).size).toBe(Object.keys(STATES).length);
  });
});
