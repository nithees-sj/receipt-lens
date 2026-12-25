/**
 * The shapes the API sends and receives. They come from the backend's OpenAPI file
 * (api/openapi.json, written from the Pydantic models) through `npm run api-types`,
 * so the web app and the API cannot drift apart. Do not write API shapes by hand here.
 */
import type { components } from './schema.gen';

type Schemas = components['schemas'];

export type BillState = Schemas['BillState'];
export type Category = Schemas['Category'];
export type Item = Schemas['Item-Output'];
export type ItemInput = Schemas['Item-Input'];
export type Adjustment = Schemas['Adjustment'];
export type TotalCheck = Schemas['TotalCheck'];
export type BillSummary = Schemas['BillSummary'];
export type ReadingInfo = Schemas['ReadingInfo'];
export type RepeatOf = Schemas['RepeatOf'];
export type Bill = Schemas['Bill'];
export type BillList = Schemas['BillList'];
export type Me = Schemas['Me'];
export type UploadForm = Schemas['UploadForm'];
export type CreateBillRequest = Schemas['CreateBillRequest'];
export type CreateBillResponse = Schemas['CreateBillResponse'];
export type BillCorrection = Schemas['BillCorrection'];
export type CategoryTotal = Schemas['CategoryTotal'];
export type DayTotal = Schemas['DayTotal'];
export type ShopTotal = Schemas['ShopTotal'];
export type CurrencySpending = Schemas['CurrencySpending'];
export type Spending = Schemas['Spending'];
export type LiveTest = Schemas['LiveTest'];
export type Status = Schemas['Status'];
export type GuestSession = Schemas['GuestSession'];
export type ApiError = Schemas['ApiErrorBody'];

export type AdjustmentKind = Adjustment['kind'];
export type TaxMode = NonNullable<TotalCheck['taxMode']>;
export type BillSource = BillSummary['source'];
export type CategorySource = NonNullable<Bill['categorySource']>;
export type Reason = BillSummary['reasons'][number];
export type Quality = Bill['quality'][number];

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
