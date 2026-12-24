import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
  type InfiniteData,
} from '@tanstack/react-query';
import { useEffect } from 'react';
import { config } from '../app/config';
import { isUnfinished } from '../lib/states';
import { api } from './client';
import type {
  Bill,
  BillList,
  BillState,
  BillSummary,
  Category,
  Me,
  Spending,
  Status,
} from './types';

export interface BillFilters {
  month?: string;
  category?: Category;
  state?: BillState;
  q?: string;
}

export const keys = {
  me: ['me'] as const,
  billLists: ['bills'] as const,
  bills: (filters: BillFilters) => ['bills', filters] as const,
  bill: (billId: string) => ['bill', billId] as const,
  spending: (month: string | null) => ['spending', month ?? 'latest'] as const,
  status: ['status'] as const,
};

function query(filters: BillFilters, cursor: string | null): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value) params.set(key, String(value));
  }
  if (cursor) params.set('cursor', cursor);
  const text = params.toString();
  return text ? `?${text}` : '';
}

export function useMe() {
  return useQuery({ queryKey: keys.me, queryFn: () => api<Me>('/me') });
}

export function useBills(filters: BillFilters) {
  return useInfiniteQuery({
    queryKey: keys.bills(filters),
    queryFn: ({ pageParam, signal }) =>
      api<BillList>(`/bills${query(filters, pageParam)}`, { signal }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.nextCursor,
  });
}

export function useBill(billId: string) {
  return useQuery({
    queryKey: keys.bill(billId),
    queryFn: ({ signal }) => api<Bill>(`/bills/${encodeURIComponent(billId)}`, { signal }),
  });
}

/** Spending for a month, or for the latest month with bills when no month is given. */
export function useSpending(month: string | null) {
  return useQuery({
    queryKey: keys.spending(month),
    queryFn: ({ signal }) =>
      api<Spending>(`/spending${month ? `?month=${month}` : ''}`, { signal }),
  });
}

export function useStatus() {
  return useQuery({
    queryKey: keys.status,
    queryFn: ({ signal }) => api<Status>('/status', { signal }),
    refetchInterval: 10_000,
  });
}

/** Every bill currently held in any cached list. */
export function useCachedBills(): BillSummary[] {
  const queryClient = useQueryClient();
  return queryClient
    .getQueriesData<InfiniteData<BillList>>({ queryKey: keys.billLists })
    .flatMap(([, data]) => data?.pages.flatMap((page) => page.bills) ?? []);
}

/** Put fresh copies of some bills into every cached list that holds them. */
export function useMergeBills(): (fresh: BillSummary[]) => void {
  const queryClient = useQueryClient();
  return (fresh) => {
    const byId = new Map(fresh.map((bill) => [bill.billId, bill]));
    queryClient.setQueriesData<InfiniteData<BillList>>({ queryKey: keys.billLists }, (data) =>
      data
        ? {
            ...data,
            pages: data.pages.map((page) => ({
              ...page,
              bills: page.bills.map((bill) => byId.get(bill.billId) ?? bill),
            })),
          }
        : data,
    );
  };
}

/**
 * While any bill is unfinished, ask for just those bills every two seconds.
 * When a bill finishes, refresh the views that depend on it. Polling stops by
 * itself once nothing is left in progress.
 */
export function usePollUnfinished(billIds: readonly string[]): void {
  const queryClient = useQueryClient();
  const merge = useMergeBills();
  const idList = [...new Set(billIds)].sort().slice(0, 25).join(',');

  const { data } = useQuery({
    queryKey: ['bill-updates', idList],
    queryFn: ({ signal }) => api<BillList>(`/bills?ids=${idList}`, { signal }),
    enabled: idList.length > 0,
    refetchInterval: config.pollMs,
    refetchIntervalInBackground: true,
  });

  useEffect(() => {
    if (!data) return;
    merge(data.bills);
    const finished = data.bills.filter((bill) => !isUnfinished(bill.state));
    for (const bill of data.bills) {
      void queryClient.invalidateQueries({ queryKey: keys.bill(bill.billId) });
    }
    if (finished.length > 0) {
      void queryClient.invalidateQueries({ queryKey: keys.me });
      void queryClient.invalidateQueries({ queryKey: ['spending'] });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- merge is rebuilt each render
  }, [data, queryClient]);
}
