import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Form } from 'react-aria-components';
import { api, ApiProblem } from '../api/client';
import { keys } from '../api/queries';
import {
  CATEGORIES,
  type AdjustmentKind,
  type Bill,
  type BillCorrection,
  type Category,
} from '../api/types';
import { Button } from '../components/Button';
import { Dialog, DialogActions } from '../components/Dialog';
import { Banner } from '../components/Feedback';
import { SelectField, TextField, type Choice } from '../components/Field';
import { minorToInput, parseMoneyInput } from '../lib/money';
import styles from './BillEditor.module.css';

const CURRENCIES: Choice<string>[] = ['INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD', 'THB', 'JPY'].map(
  (code) => ({
    id: code,
    label: code,
  }),
);
const KINDS: Choice<AdjustmentKind>[] = [
  { id: 'tax', label: 'Tax' },
  { id: 'charge', label: 'Charge' },
  { id: 'discount', label: 'Discount' },
  { id: 'round_off', label: 'Round-off' },
];
const CATEGORY_CHOICES: Choice<Category>[] = CATEGORIES.map((c) => ({ id: c, label: c }));

interface LineDraft {
  key: string;
  description: string;
  quantity: string;
  amount: string;
}

interface AdjustmentDraft {
  key: string;
  kind: AdjustmentKind;
  label: string;
  amount: string;
}

interface Draft {
  shopName: string;
  billDate: string;
  category: Category | null;
  currency: string;
  total: string;
  items: LineDraft[];
  adjustments: AdjustmentDraft[];
}

function draftOf(bill: Bill): Draft {
  const currency = bill.currency;
  return {
    shopName: bill.shopName ?? '',
    billDate: bill.billDate ?? '',
    category: bill.category,
    currency,
    total: bill.totalMinor === null ? '' : minorToInput(bill.totalMinor, currency),
    items: bill.items.map((item) => ({
      key: crypto.randomUUID(),
      description: item.description,
      quantity: item.quantity ?? '',
      amount: minorToInput(item.amountMinor, currency),
    })),
    adjustments: bill.adjustments.map((adjustment) => ({
      key: crypto.randomUUID(),
      kind: adjustment.kind,
      label: adjustment.label,
      amount: minorToInput(adjustment.amountMinor, currency),
    })),
  };
}

type Errors = Record<string, string>;

/** Turn the draft into a correction, or list what needs fixing first. */
function correctionOf(draft: Draft): { correction: BillCorrection | null; errors: Errors } {
  const errors: Errors = {};
  const money = (key: string, text: string): number => {
    const minor = parseMoneyInput(text, draft.currency);
    if (minor === null) errors[key] = 'Type an amount like 1,234.50.';
    return minor ?? 0;
  };
  const items = draft.items.map((line) => ({
    description: line.description.trim(),
    quantity: line.quantity.trim() || null,
    amountMinor: money(`item-${line.key}`, line.amount),
  }));
  const adjustments = draft.adjustments.map((line) => ({
    kind: line.kind,
    label: line.label.trim() || (KINDS.find((k) => k.id === line.kind)?.label ?? 'Adjustment'),
    amountMinor: money(`adjustment-${line.key}`, line.amount),
  }));
  const totalMinor = draft.total.trim() ? money('total', draft.total) : null;
  if (Object.keys(errors).length > 0) return { correction: null, errors };
  return {
    correction: {
      shopName: draft.shopName.trim() || null,
      billDate: draft.billDate || null,
      category: draft.category,
      currency: draft.currency,
      items,
      adjustments,
      totalMinor,
    },
    errors,
  };
}

interface BillEditorProps {
  bill: Bill;
  onDone: (message: string) => void;
  onCancel: () => void;
}

export function BillEditor({ bill, onDone, onCancel }: BillEditorProps) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<Draft>(() => draftOf(bill));
  const [errors, setErrors] = useState<Errors>({});
  const [conflict, setConflict] = useState<Bill | null>(null);

  const save = useMutation({
    mutationFn: ({ correction, version }: { correction: BillCorrection; version: number }) =>
      api<Bill>(`/bills/${bill.billId}`, {
        method: 'PATCH',
        json: correction,
        headers: { 'If-Match': String(version) },
      }),
    onSuccess: (saved) => {
      onDone(
        saved.state === 'done'
          ? 'Changes saved. The bill adds up.'
          : 'Changes saved. The bill still needs your check.',
      );
    },
    onError: (failure) => {
      if (failure instanceof ApiProblem && failure.code === 'version_conflict') {
        setConflict(failure.details.current as Bill);
      }
    },
  });

  const set = <K extends keyof Draft>(key: K, value: Draft[K]): void => {
    setDraft((current) => ({ ...current, [key]: value }));
  };
  const setItem = (key: string, change: Partial<LineDraft>): void => {
    set(
      'items',
      draft.items.map((line) => (line.key === key ? { ...line, ...change } : line)),
    );
  };
  const setAdjustment = (key: string, change: Partial<AdjustmentDraft>): void => {
    set(
      'adjustments',
      draft.adjustments.map((line) => (line.key === key ? { ...line, ...change } : line)),
    );
  };

  const submit = (event: { preventDefault: () => void }, version = bill.version): void => {
    event.preventDefault();
    const { correction, errors: found } = correctionOf(draft);
    setErrors(found);
    if (correction) save.mutate({ correction, version });
  };

  const saveAnyway = (): void => {
    const { correction } = correctionOf(draft);
    if (correction && conflict) save.mutate({ correction, version: conflict.version });
    setConflict(null);
  };

  const otherProblem =
    save.isError && !(save.error instanceof ApiProblem && save.error.code === 'version_conflict')
      ? save.error instanceof ApiProblem
        ? save.error.message
        : 'We could not save your changes. Try again.'
      : null;

  return (
    <Form className={styles.editor} onSubmit={submit} aria-label="Correct the bill details">
      {otherProblem && (
        <Banner tone="problem" icon="alert">
          {otherProblem}
        </Banner>
      )}
      <TextField
        label="Shop"
        value={draft.shopName}
        onChange={(v) => {
          set('shopName', v);
        }}
      />
      <div className={styles.pair}>
        <TextField
          label="Date"
          type="date"
          value={draft.billDate}
          onChange={(v) => {
            set('billDate', v);
          }}
        />
        <SelectField
          label="Category"
          choices={CATEGORY_CHOICES}
          value={draft.category}
          onChange={(v) => {
            set('category', v);
          }}
        />
      </div>
      <fieldset className={styles.section}>
        <legend>Items</legend>
        {draft.items.map((line, index) => (
          <div key={line.key} className={styles.line}>
            <TextField
              label={`Item ${String(index + 1)}`}
              value={line.description}
              onChange={(v) => {
                setItem(line.key, { description: v });
              }}
            />
            <TextField
              label="Quantity"
              value={line.quantity}
              onChange={(v) => {
                setItem(line.key, { quantity: v });
              }}
            />
            <TextField
              label="Amount"
              inputMode="decimal"
              value={line.amount}
              error={errors[`item-${line.key}`] ?? null}
              onChange={(v) => {
                setItem(line.key, { amount: v });
              }}
            />
            <Button
              variant="quiet"
              icon="trash"
              iconLabel={`Remove item ${String(index + 1)}`}
              onPress={() => {
                set(
                  'items',
                  draft.items.filter((l) => l.key !== line.key),
                );
              }}
            />
          </div>
        ))}
        <span>
          <Button
            variant="quiet"
            icon="plus"
            onPress={() => {
              set('items', [
                ...draft.items,
                { key: crypto.randomUUID(), description: '', quantity: '1', amount: '' },
              ]);
            }}
          >
            Add an item
          </Button>
        </span>
      </fieldset>
      <fieldset className={styles.section}>
        <legend>Tax, charges, discounts and round-off</legend>
        {draft.adjustments.map((line, index) => (
          <div key={line.key} className={`${styles.line} ${styles.adjustment}`}>
            <SelectField
              label="Kind"
              choices={KINDS}
              value={line.kind}
              onChange={(v) => {
                if (v) setAdjustment(line.key, { kind: v });
              }}
            />
            <TextField
              label="Label"
              value={line.label}
              onChange={(v) => {
                setAdjustment(line.key, { label: v });
              }}
            />
            <TextField
              label="Amount"
              inputMode="decimal"
              value={line.amount}
              error={errors[`adjustment-${line.key}`] ?? null}
              onChange={(v) => {
                setAdjustment(line.key, { amount: v });
              }}
            />
            <Button
              variant="quiet"
              icon="trash"
              iconLabel={`Remove line ${String(index + 1)}`}
              onPress={() => {
                set(
                  'adjustments',
                  draft.adjustments.filter((l) => l.key !== line.key),
                );
              }}
            />
          </div>
        ))}
        <span>
          <Button
            variant="quiet"
            icon="plus"
            onPress={() => {
              set('adjustments', [
                ...draft.adjustments,
                { key: crypto.randomUUID(), kind: 'tax', label: '', amount: '' },
              ]);
            }}
          >
            Add a line
          </Button>
        </span>
      </fieldset>
      <div className={styles.pair}>
        <SelectField
          label="Currency"
          choices={CURRENCIES}
          value={draft.currency}
          onChange={(v) => {
            if (v) set('currency', v);
          }}
        />
        <TextField
          label="Total"
          inputMode="decimal"
          value={draft.total}
          error={errors.total ?? null}
          onChange={(v) => {
            set('total', v);
          }}
        />
      </div>
      <div className={styles.actions}>
        <Button type="submit" variant="primary" isDisabled={save.isPending}>
          {save.isPending ? 'Saving changes' : 'Save changes'}
        </Button>
        <Button variant="secondary" onPress={onCancel}>
          Cancel
        </Button>
      </div>
      <Dialog
        title="This bill changed somewhere else"
        isOpen={conflict !== null}
        onOpenChange={(open) => {
          if (!open) setConflict(null);
        }}
      >
        <p>
          Someone saved a different version of this bill, perhaps in another tab, after you started
          editing. Your changes are not saved yet.
        </p>
        <DialogActions>
          <Button
            variant="secondary"
            onPress={() => {
              if (conflict) queryClient.setQueryData(keys.bill(bill.billId), conflict);
              setConflict(null);
              onCancel();
            }}
          >
            Show the newer version
          </Button>
          <Button variant="primary" onPress={saveAnyway}>
            Save my changes over it
          </Button>
        </DialogActions>
      </Dialog>
    </Form>
  );
}
