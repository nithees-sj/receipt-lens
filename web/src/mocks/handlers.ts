import { delay, http, HttpResponse, type JsonBodyType } from 'msw';
import type {
  Bill,
  BillCorrection,
  CreateBillRequest,
  CurrencySpending,
  Me,
  Spending,
  Status,
  UploadForm,
} from '../api/types';
import { config } from '../app/config';
import { SAMPLE_ANSWERS, sampleBill } from '../fixtures/sampleBill';
import { addMonths, formatDayMonth, todayInIndia } from '../lib/dates';
import { isUnfinished } from '../lib/states';
import {
  blankBill,
  EDGE_ANSWERS,
  newId,
  recheck,
  resetForGuest,
  sortNewestFirst,
  summary,
  unknownPhotoAnswer,
  type Store,
} from './store';

const API = config.apiBase;
const STORAGE = '/mock-storage';
const PAGE_SIZE = 20;

type Answer = { kind: 'sample'; index: number } | { kind: 'edge'; index: number };

function problem(status: number, code: string, message: string, details: JsonBodyType = {}) {
  return HttpResponse.json({ code, message, details }, { status });
}

async function sha256Hex(blob: Blob): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer());
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

let knownPhotos: Promise<Map<string, Answer>> | null = null;

/** SHA-256 of every sample photo, so an uploaded sample is recognised like the fake reader does. */
function photoAnswers(): Promise<Map<string, Answer>> {
  knownPhotos ??= (async () => {
    const entries = await Promise.all([
      ...SAMPLE_ANSWERS.map(async (s, index) => {
        const blob = await (await fetch(`/${s.photo}`)).blob();
        return [await sha256Hex(blob), { kind: 'sample', index }] as const;
      }),
      ...EDGE_ANSWERS.map(async (e, index) => {
        const blob = await (await fetch(`/${e.photo}`)).blob();
        return [await sha256Hex(blob), { kind: 'edge', index }] as const;
      }),
    ]);
    return new Map<string, Answer>(entries);
  })();
  return knownPhotos;
}

function endOfDayInIndia(): string {
  const tomorrow = new Date(Date.parse(`${todayInIndia()}T00:00:00+05:30`) + 86_400_000);
  return tomorrow.toISOString();
}

function kindOf(request: Request): 'guest' | 'member' | null {
  const header = request.headers.get('Authorization') ?? '';
  const match = /^Bearer mock\.(guest|member)\./.exec(header);
  return match ? (match[1] as 'guest' | 'member') : null;
}

/** Work out a month's spending from the bills, the way the API does. */
function spending(store: Store, month: string | null): Spending {
  const counted = store.bills.filter((b) => b.state === 'done' && b.totalMinor !== null);
  const latest =
    sortNewestFirst(counted)[0]?.effectiveDate.slice(0, 7) ?? todayInIndia().slice(0, 7);
  const chosen = month ?? latest;
  const previous = addMonths(chosen, -1);
  const inMonth = (m: string) => counted.filter((b) => b.effectiveDate.startsWith(m));
  const currencies = [...new Set(inMonth(chosen).map((b) => b.currency))].sort((a, b) =>
    a === 'INR' ? -1 : b === 'INR' ? 1 : a.localeCompare(b),
  );
  const result: CurrencySpending[] = currencies.map((currency) => {
    const bills = inMonth(chosen).filter((b) => b.currency === currency);
    const before = inMonth(previous).filter((b) => b.currency === currency);
    const sum = (list: readonly Bill[]) =>
      list.reduce((total, b) => total + (b.totalMinor ?? 0), 0);
    const group = <K extends string>(key: (b: Bill) => K) => {
      const map = new Map<K, Bill[]>();
      for (const bill of bills) map.set(key(bill), [...(map.get(key(bill)) ?? []), bill]);
      return [...map.entries()];
    };
    return {
      currency,
      totalMinor: sum(bills),
      previousTotalMinor: before.length > 0 ? sum(before) : null,
      billCount: bills.length,
      byCategory: group((b) => b.category ?? 'Other')
        .map(([category, list]) => ({ category, totalMinor: sum(list), billCount: list.length }))
        .sort((a, b) => b.totalMinor - a.totalMinor),
      byDay: group((b) => b.effectiveDate)
        .map(([date, list]) => ({ date, totalMinor: sum(list) }))
        .sort((a, b) => a.date.localeCompare(b.date)),
      // Refunds can leave a shop at zero or below; those are not "biggest shops".
      topShops: group((b) => b.shopName ?? 'Unknown shop')
        .map(([shopName, list]) => ({ shopName, totalMinor: sum(list), billCount: list.length }))
        .filter((shop) => shop.totalMinor > 0)
        .sort((a, b) => b.totalMinor - a.totalMinor)
        .slice(0, 5),
    };
  });
  const notCounted = store.bills.filter(
    (b) => b.state === 'needs_check' && b.effectiveDate.startsWith(chosen),
  ).length;
  return { month: chosen, currencies: result, notCountedCount: notCounted };
}

/** Text cells that a spreadsheet would treat as a formula get a leading apostrophe. */
function safeCell(text: string): string {
  const guarded = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
  return /[",\n]/.test(guarded) ? `"${guarded.replaceAll('"', '""')}"` : guarded;
}

function amount(minor: number): string {
  const sign = minor < 0 ? '-' : '';
  const digits = String(Math.abs(minor)).padStart(3, '0');
  return `${sign}${digits.slice(0, -2)}.${digits.slice(-2)}`;
}

function csv(store: Store, month: string): string {
  const rows = sortNewestFirst(store.bills).filter(
    (b) => b.state === 'done' && b.effectiveDate.startsWith(month),
  );
  const lines = ['Date,Shop,Category,Currency,Total'];
  for (const b of rows) {
    lines.push(
      [
        b.effectiveDate,
        safeCell(b.shopName ?? ''),
        safeCell(b.category ?? ''),
        b.currency,
        amount(b.totalMinor ?? 0),
      ].join(','),
    );
  }
  return `${lines.join('\r\n')}\r\n`;
}

function uploadForm(billId: string): UploadForm {
  return {
    url: `${location.origin}${STORAGE}/upload`,
    fields: { key: `photos/mock/${billId}.jpg`, 'Content-Type': 'image/jpeg', policy: 'mock' },
    expiresAt: new Date(Date.now() + 5 * 60_000).toISOString(),
  };
}

function replace(store: Store, bill: Bill): Bill {
  store.bills = store.bills.map((b) => (b.billId === bill.billId ? bill : b));
  return bill;
}

/** Move a bill through waiting and reading, then give the mock reader's answer. */
function startReading(store: Store, billId: string): void {
  const slow = store.scenario === 'slow';
  const started = Date.now();
  setTimeout(
    () => {
      const bill = store.bills.find((b) => b.billId === billId);
      if (bill?.state !== 'waiting') return;
      replace(store, { ...bill, state: 'reading', updatedAt: new Date().toISOString() });
      setTimeout(
        () => {
          void finishReading(store, billId, started);
        },
        slow ? 7000 : 2500,
      );
    },
    slow ? 3000 : 1200,
  );
}

async function finishReading(store: Store, billId: string, started: number): Promise<void> {
  const bill = store.bills.find((b) => b.billId === billId);
  if (bill?.state !== 'reading') return;
  const answers = await photoAnswers();
  const answer = answers.get(store.hashes.get(billId) ?? '');
  const now = new Date().toISOString();
  const latencyMs = Date.now() - started;
  store.latencies.push(latencyMs);
  const reading = {
    modelId: 'mock-reader',
    promptVersion: 'mock',
    inputTokens: 0,
    outputTokens: 0,
    latencyMs,
    attempts: 1,
    readAt: now,
  };
  const base = { ...bill, reading, updatedAt: now, version: bill.version + 1 };
  if (answer?.kind === 'edge') {
    const edge = EDGE_ANSWERS[answer.index];
    replace(
      store,
      edge?.result === 'not_bill'
        ? { ...base, state: 'not_bill' }
        : { ...base, state: 'needs_check', reasons: ['two_bills'] },
    );
    return;
  }
  const sample = answer ? SAMPLE_ANSWERS[answer.index] : undefined;
  const read = sample
    ? sampleBill(sample, billId, bill.createdAt)
    : { ...base, ...unknownPhotoAnswer(), billDate: todayInIndia(), billDateRaw: null };
  const repeat = store.bills.find(
    (b) =>
      b.billId !== billId &&
      b.shopName === read.shopName &&
      b.billDate === read.billDate &&
      b.totalMinor === read.totalMinor,
  );
  const result = recheck({
    ...base,
    shopName: read.shopName,
    billDate: read.billDate,
    billDateRaw: read.billDateRaw,
    currency: read.currency,
    category: read.category,
    categorySource: 'ai',
    items: read.items,
    adjustments: read.adjustments,
    totalMinor: read.totalMinor,
    reasons: repeat ? ['possible_repeat'] : [],
    repeatOf: repeat
      ? { billId: repeat.billId, shopName: repeat.shopName, billDate: repeat.billDate }
      : null,
  });
  replace(store, result);
}

export function handlers(store: Store) {
  const slow = async () => {
    if (store.scenario === 'slow') await delay(2500);
  };
  const authed = (request: Request) => kindOf(request) !== null;

  const data = [
    http.get(`${API}/me`, ({ request }) => {
      const kind = kindOf(request);
      if (!kind) return problem(401, 'signed_out', 'Sign in to see this.');
      const me: Me =
        kind === 'guest'
          ? {
              userId: 'mock-guest',
              isGuest: true,
              email: null,
              reads: {
                used: store.readsUsed,
                limit: store.readLimit,
                scope: 'guest',
                resetsAt: null,
              },
              guestExpiresAt: new Date(Date.parse(store.guestSince) + 24 * 3_600_000).toISOString(),
            }
          : {
              userId: 'mock-member',
              isGuest: false,
              email: 'member@example.com',
              reads: {
                used: store.readsUsed,
                limit: 25,
                scope: 'member',
                resetsAt: endOfDayInIndia(),
              },
              guestExpiresAt: null,
            };
      return HttpResponse.json(me);
    }),

    http.get(`${API}/bills`, ({ request }) => {
      if (!authed(request)) return problem(401, 'signed_out', 'Sign in to see this.');
      const url = new URL(request.url);
      const ids = url.searchParams.get('ids');
      if (ids) {
        const wanted = new Set(ids.split(',').slice(0, 25));
        return HttpResponse.json({
          bills: store.bills.filter((b) => wanted.has(b.billId)).map(summary),
          nextCursor: null,
        });
      }
      const month = url.searchParams.get('month');
      const category = url.searchParams.get('category');
      const state = url.searchParams.get('state');
      const q = url.searchParams.get('q')?.toLowerCase().trim();
      const list = sortNewestFirst(store.bills).filter(
        (b) =>
          (!month || b.effectiveDate.startsWith(month)) &&
          (!category || b.category === category) &&
          (!state || b.state === state) &&
          (!q || (b.shopName ?? '').toLowerCase().includes(q)),
      );
      const start = Number(url.searchParams.get('cursor') ?? '0');
      const page = list.slice(start, start + PAGE_SIZE);
      const next = start + PAGE_SIZE < list.length ? String(start + PAGE_SIZE) : null;
      return HttpResponse.json({ bills: page.map(summary), nextCursor: next });
    }),

    http.get(`${API}/bills/:billId`, ({ request, params }) => {
      if (!authed(request)) return problem(401, 'signed_out', 'Sign in to see this.');
      const bill = store.bills.find((b) => b.billId === params.billId);
      if (!bill) return problem(404, 'not_found', 'This bill is not here.');
      return HttpResponse.json(bill);
    }),

    http.get(`${API}/spending`, ({ request }) => {
      if (!authed(request)) return problem(401, 'signed_out', 'Sign in to see this.');
      return HttpResponse.json(spending(store, new URL(request.url).searchParams.get('month')));
    }),

    http.get(`${API}/spending/export`, ({ request }) => {
      if (!authed(request)) return problem(401, 'signed_out', 'Sign in to see this.');
      const month = new URL(request.url).searchParams.get('month') ?? todayInIndia().slice(0, 7);
      return new HttpResponse(csv(store, month), {
        headers: {
          'Content-Type': 'text/csv; charset=utf-8',
          'Content-Disposition': `attachment; filename="receipt-lens-${month}.csv"`,
        },
      });
    }),

    http.get(`${API}/status`, () => {
      const today = todayInIndia();
      const readToday = store.bills.filter(
        (b) =>
          b.reading && b.source !== 'sample' && todayInIndia(new Date(b.reading.readAt)) === today,
      );
      const status: Status = {
        waiting: store.bills.filter((b) => b.state === 'waiting').length,
        reading: store.bills.filter((b) => b.state === 'reading').length,
        doneToday: readToday.filter((b) => b.state !== 'failed').length,
        failedToday: readToday.filter((b) => b.state === 'failed').length,
        queueDepth: store.bills.filter((b) => b.state === 'waiting').length,
        deadLetters: store.scenario === 'measured' ? 0 : null,
        averageReadMs:
          store.latencies.length > 0
            ? Math.round(store.latencies.reduce((a, b) => a + b, 0) / store.latencies.length)
            : null,
        lastLiveTest:
          store.scenario === 'measured'
            ? {
                ranAt: new Date(Date.now() - 26 * 3_600_000).toISOString(),
                passed: true,
                summary: 'Example values for design review. This is not a real run.',
                billsSent: 100,
                billsFinished: 100,
                durationSeconds: 222,
                accuracy: { totalPercent: 95, datePercent: 97.5, shopPercent: 92.5 },
                costFor100BillsUsd: 0.12,
              }
            : null,
        measuredAt: new Date().toISOString(),
      };
      return HttpResponse.json(status);
    }),
  ];

  const actions = [
    http.post(`${API}/guest`, async () => {
      await slow();
      if (store.scenario === 'guests-full') {
        return problem(
          429,
          'guests_full',
          'Too many guest sessions started in the last hour. Try again later, or create an account.',
        );
      }
      resetForGuest(store);
      return HttpResponse.json({
        accessToken: `mock.guest.${String(Date.now())}`,
        refreshToken: 'mock-refresh-guest',
        expiresIn: 3600,
        clientId: 'mock-guest-client',
      });
    }),

    http.post(`${API}/bills`, async ({ request }) => {
      if (!authed(request)) return problem(401, 'signed_out', 'Sign in to see this.');
      const body = (await request.json()) as CreateBillRequest;
      const existing = [...store.hashes.entries()].find(([, hash]) => hash === body.sha256);
      const known = (await photoAnswers()).get(body.sha256);
      const seeded =
        known?.kind === 'sample' && SAMPLE_ANSWERS[known.index]?.set === 'guest'
          ? store.bills.find(
              (b) => b.source === 'sample' && b.shopName === SAMPLE_ANSWERS[known.index]?.shopName,
            )
          : undefined;
      const repeatOf = existing ? store.bills.find((b) => b.billId === existing[0]) : seeded;
      if (repeatOf) {
        const addedOn = formatDayMonth(todayInIndia(new Date(repeatOf.createdAt)));
        return problem(409, 'duplicate_photo', `You already added this bill on ${addedOn}.`, {
          billId: repeatOf.billId,
          addedOn: repeatOf.createdAt,
        });
      }
      const limit = kindOf(request) === 'guest' ? store.readLimit : 25;
      if (store.readsUsed >= limit) {
        return problem(
          429,
          'limit_reached',
          kindOf(request) === 'guest'
            ? 'You have used the 3 free reads in this guest session. Create an account to read 25 bills a day.'
            : 'You have read 25 bills today. You can read more after midnight.',
          { scope: kindOf(request), limit, resetsAt: endOfDayInIndia() },
        );
      }
      store.readsUsed += 1;
      const bill = blankBill(newId(store), new Date().toISOString(), body.source);
      store.bills.push(bill);
      store.hashes.set(bill.billId, body.sha256);
      return HttpResponse.json(
        { bill: summary(bill), upload: uploadForm(bill.billId) },
        { status: 201 },
      );
    }),

    http.post(`${API}/bills/:billId/upload-form`, ({ params }) => {
      const id = String(params.billId);
      if (!store.bills.some((b) => b.billId === id))
        return problem(404, 'not_found', 'This bill is not here.');
      return HttpResponse.json(uploadForm(id));
    }),

    http.post(`${API}/bills/:billId/uploaded`, ({ params }) => {
      const bill = store.bills.find((b) => b.billId === params.billId);
      if (!bill) return problem(404, 'not_found', 'This bill is not here.');
      if (bill.state === 'uploading') {
        replace(store, {
          ...bill,
          state: 'waiting',
          photoUrl: `${STORAGE}/photos/${bill.billId}`,
          updatedAt: new Date().toISOString(),
        });
        startReading(store, bill.billId);
      }
      return HttpResponse.json(
        summary(store.bills.find((b) => b.billId === params.billId) ?? bill),
      );
    }),

    http.patch(`${API}/bills/:billId`, async ({ request, params }) => {
      await slow();
      const bill = store.bills.find((b) => b.billId === params.billId);
      if (!bill) return problem(404, 'not_found', 'This bill is not here.');
      if (isUnfinished(bill.state)) {
        return problem(
          409,
          'still_reading',
          'This bill is still being read. Wait a moment, then try again.',
        );
      }
      if (request.headers.get('If-Match') !== String(bill.version)) {
        return problem(409, 'version_conflict', 'This bill was changed in another tab.', {
          current: bill,
        });
      }
      const change = (await request.json()) as BillCorrection;
      const corrected = recheck({
        ...bill,
        ...change,
        items: change.items.map((line) => ({ ...line, quantity: line.quantity ?? null })),
        categorySource: change.category === bill.category ? bill.categorySource : 'person',
        reasons: bill.reasons.filter((r) => r === 'possible_repeat'),
        version: bill.version + 1,
        updatedAt: new Date().toISOString(),
      });
      return HttpResponse.json(replace(store, corrected));
    }),

    http.post(`${API}/bills/:billId/accept`, ({ request, params }) => {
      const bill = store.bills.find((b) => b.billId === params.billId);
      if (!bill) return problem(404, 'not_found', 'This bill is not here.');
      if (request.headers.get('If-Match') !== String(bill.version)) {
        return problem(409, 'version_conflict', 'This bill was changed in another tab.', {
          current: bill,
        });
      }
      const reasons = bill.reasons.filter((r) => r !== 'total_mismatch' && r !== 'possible_repeat');
      return HttpResponse.json(
        replace(store, {
          ...bill,
          reasons,
          repeatOf: null,
          state: reasons.length === 0 ? 'done' : 'needs_check',
          check: bill.check
            ? {
                ...bill.check,
                acceptedByPerson:
                  bill.reasons.includes('total_mismatch') || bill.check.acceptedByPerson,
              }
            : null,
          version: bill.version + 1,
          updatedAt: new Date().toISOString(),
        }),
      );
    }),

    http.post(`${API}/bills/:billId/retry`, ({ params }) => {
      const bill = store.bills.find((b) => b.billId === params.billId);
      if (!bill) return problem(404, 'not_found', 'This bill is not here.');
      if (bill.state !== 'failed' || bill.retriesLeft <= 0) {
        return problem(
          409,
          'cannot_retry',
          'This bill cannot be read again. Type the details in yourself.',
        );
      }
      replace(store, {
        ...bill,
        state: 'waiting',
        failure: null,
        retriesLeft: bill.retriesLeft - 1,
        version: bill.version + 1,
      });
      startReading(store, bill.billId);
      return HttpResponse.json(store.bills.find((b) => b.billId === bill.billId));
    }),

    http.delete(`${API}/bills/:billId`, ({ params }) => {
      const bill = store.bills.find((b) => b.billId === params.billId);
      if (!bill) return problem(404, 'not_found', 'This bill is not here.');
      if (bill.state === 'uploading') store.readsUsed = Math.max(0, store.readsUsed - 1);
      store.bills = store.bills.filter((b) => b.billId !== bill.billId);
      store.hashes.delete(bill.billId);
      store.photos.delete(bill.billId);
      return new HttpResponse(null, { status: 204 });
    }),

    http.delete(`${API}/account`, async () => {
      await slow();
      store.bills = [];
      store.hashes.clear();
      store.photos.clear();
      return new HttpResponse(null, { status: 204 });
    }),
  ];

  const storage = [
    http.post(`${STORAGE}/upload`, async ({ request }) => {
      if (store.scenario === 'upload-stops') return HttpResponse.error();
      await slow();
      const form = await request.formData();
      const keyField = form.get('key');
      const key = typeof keyField === 'string' ? keyField : '';
      const file = form.get('file');
      const billId = /\/([^/]+)\.jpg$/.exec(key)?.[1];
      if (!billId || !(file instanceof Blob)) return new HttpResponse(null, { status: 400 });
      store.photos.set(billId, file);
      return new HttpResponse(null, { status: 204 });
    }),
    http.get(`${STORAGE}/photos/:billId`, ({ params }) => {
      const photo = store.photos.get(String(params.billId));
      if (!photo) return new HttpResponse(null, { status: 404 });
      return new HttpResponse(photo, { headers: { 'Content-Type': 'image/jpeg' } });
    }),
  ];

  const cognito = http.post(config.cognitoEndpoint, async ({ request }) => {
    await slow();
    const action = (request.headers.get('X-Amz-Target') ?? '').split('.').pop() ?? '';
    const body = (await request.json()) as Record<string, unknown>;
    const params = (body.AuthParameters ?? {}) as Record<string, string>;
    const fail = (type: string, message = '') =>
      HttpResponse.json({ __type: type, message }, { status: 400 });
    const username = params.USERNAME ?? (typeof body.Username === 'string' ? body.Username : '');
    if (action === 'InitiateAuth') {
      if (body.AuthFlow === 'REFRESH_TOKEN_AUTH') {
        const kind = params.REFRESH_TOKEN === 'mock-refresh-guest' ? 'guest' : 'member';
        return HttpResponse.json({
          AuthenticationResult: {
            AccessToken: `mock.${kind}.${String(Date.now())}`,
            ExpiresIn: 3600,
          },
        });
      }
      if (params.PASSWORD === 'wrong-password')
        return fail('NotAuthorizedException', 'Incorrect username or password.');
      if (username.startsWith('unconfirmed')) return fail('UserNotConfirmedException');
      if (username.startsWith('locked'))
        return fail('NotAuthorizedException', 'Password attempts exceeded');
      return HttpResponse.json({
        AuthenticationResult: {
          AccessToken: `mock.member.${String(Date.now())}`,
          RefreshToken: 'mock-refresh-member',
          ExpiresIn: 3600,
        },
      });
    }
    if (action === 'SignUp' && username.startsWith('taken')) return fail('UsernameExistsException');
    if (action === 'ConfirmSignUp' || action === 'ConfirmForgotPassword') {
      if (body.ConfirmationCode === '000000') return fail('CodeMismatchException');
      if (body.ConfirmationCode === '111111') return fail('ExpiredCodeException');
    }
    return HttpResponse.json({});
  });

  if (store.scenario === 'error') {
    const broken = http.all(`${API}/*`, async ({ request }) => {
      if (new URL(request.url).pathname.endsWith('/guest')) return undefined;
      await delay(300);
      return problem(
        500,
        'server_error',
        'Something went wrong on our side. Try again in a minute.',
      );
    });
    return [broken, ...actions, ...storage, cognito];
  }
  if (store.scenario === 'loading') {
    const waiting = http.get(`${API}/*`, async () => {
      await delay('infinite');
      return undefined;
    });
    return [waiting, ...actions, ...storage, cognito];
  }
  if (store.scenario === 'slow') {
    const later = http.get(`${API}/*`, async () => {
      await delay(2500);
      return undefined;
    });
    return [later, ...data, ...actions, ...storage, cognito];
  }
  return [...data, ...actions, ...storage, cognito];
}
