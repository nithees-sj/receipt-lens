/**
 * The shapes the API sends and receives. Stage 3 generates these from the
 * backend's OpenAPI file; until then they are written to match docs/PLAN.md.
 */

export type BillState =
  'uploading' | 'waiting' | 'reading' | 'done' | 'needs_check' | 'failed' | 'not_bill';

export type Category =
  | 'Groceries'
  | 'Food'
  | 'Travel'
  | 'Health'
  | 'Home'
  | 'Shopping'
  | 'Bills and utilities'
  | 'Other';

export type AdjustmentKind = 'tax' | 'charge' | 'discount' | 'round_off';
export type TaxMode = 'added' | 'included' | 'none';
export type BillSource = 'upload' | 'sample_photo' | 'sample';
export type CategorySource = 'ai' | 'shop_rule' | 'person';

export type Reason =
  | 'total_mismatch'
  | 'date_missing'
  | 'date_future'
  | 'date_ambiguous'
  | 'total_unreadable'
  | 'two_bills'
  | 'possible_repeat'
  | 'currency_unclear';

export type Quality = 'blurry' | 'dark' | 'cut_off' | 'rotated' | 'handwritten';

export interface Item {
  description: string;
  quantity: string | null;
  amountMinor: number;
}

export interface Adjustment {
  kind: AdjustmentKind;
  label: string;
  amountMinor: number;
}

export interface TotalCheck {
  /** True when the lines match the printed total within the rounding allowance. */
  matched: boolean;
  /** Which way of treating tax matched, or the closer one when neither did. */
  taxMode: TaxMode | null;
  itemsMinor: number;
  expectedMinor: number | null;
  differenceMinor: number | null;
  acceptedByPerson: boolean;
}

export interface BillSummary {
  billId: string;
  state: BillState;
  version: number;
  shopName: string | null;
  billDate: string | null;
  effectiveDate: string;
  currency: string;
  totalMinor: number | null;
  category: Category | null;
  source: BillSource;
  reasons: Reason[];
  createdAt: string;
  updatedAt: string;
}

export interface ReadingInfo {
  modelId: string;
  promptVersion: string;
  inputTokens: number;
  outputTokens: number;
  latencyMs: number;
  attempts: number;
  readAt: string;
}

export interface RepeatOf {
  billId: string;
  shopName: string | null;
  billDate: string | null;
}

export interface Bill extends BillSummary {
  billDateRaw: string | null;
  items: Item[];
  adjustments: Adjustment[];
  check: TotalCheck | null;
  categorySource: CategorySource | null;
  repeatOf: RepeatOf | null;
  quality: Quality[];
  reading: ReadingInfo | null;
  failure: { code: string; message: string } | null;
  retriesLeft: number;
  photoUrl: string | null;
}

export interface BillList {
  bills: BillSummary[];
  nextCursor: string | null;
}

export interface Me {
  userId: string;
  isGuest: boolean;
  email: string | null;
  reads: { used: number; limit: number; scope: 'guest' | 'member'; resetsAt: string | null };
  guestExpiresAt: string | null;
}

export interface UploadForm {
  url: string;
  fields: Record<string, string>;
  expiresAt: string;
}

export interface CreateBillRequest {
  sha256: string;
  bytes: number;
  width: number;
  height: number;
  source: 'upload' | 'sample_photo';
}

export interface CreateBillResponse {
  bill: BillSummary;
  upload: UploadForm;
}

export interface BillCorrection {
  shopName: string | null;
  billDate: string | null;
  category: Category | null;
  currency: string;
  items: Item[];
  adjustments: Adjustment[];
  totalMinor: number | null;
}

export interface CategoryTotal {
  category: Category;
  totalMinor: number;
  billCount: number;
}

export interface DayTotal {
  date: string;
  totalMinor: number;
}

export interface ShopTotal {
  shopName: string;
  totalMinor: number;
  billCount: number;
}

export interface CurrencySpending {
  currency: string;
  totalMinor: number;
  previousTotalMinor: number | null;
  billCount: number;
  byCategory: CategoryTotal[];
  byDay: DayTotal[];
  topShops: ShopTotal[];
}

export interface Spending {
  month: string;
  currencies: CurrencySpending[];
  notCountedCount: number;
}

export interface LiveTest {
  ranAt: string;
  passed: boolean;
  summary: string;
  billsSent: number;
  billsFinished: number;
  durationSeconds: number;
  accuracy: { totalPercent: number; datePercent: number; shopPercent: number } | null;
  costFor100BillsUsd: number | null;
}

export interface Status {
  waiting: number;
  reading: number;
  doneToday: number;
  failedToday: number;
  averageReadMs: number | null;
  lastLiveTest: LiveTest | null;
  measuredAt: string;
}

export interface GuestSession {
  accessToken: string;
  refreshToken: string;
  expiresIn: number;
  clientId: string;
}

export interface ApiError {
  code: string;
  message: string;
  details?: Record<string, unknown>;
}

export const CATEGORIES: readonly Category[] = [
  'Groceries',
  'Food',
  'Travel',
  'Health',
  'Home',
  'Shopping',
  'Bills and utilities',
  'Other',
];
