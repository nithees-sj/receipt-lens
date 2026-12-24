import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { api, ApiProblem } from '../api/client';
import { keys } from '../api/queries';
import type { CreateBillRequest, CreateBillResponse, UploadForm } from '../api/types';
import { formatDayMonth } from '../lib/dates';
import { PhotoProblem, preparePhoto, type PreparedPhoto } from '../lib/image';
import { useOnline } from './useOnline';
import { UploadsContext, type Upload, type UploadsValue } from './useUploads';

interface Job {
  file: Blob;
  source: CreateBillRequest['source'];
  prepared: PreparedPhoto | null;
  form: UploadForm | null;
  /** Network failures in a row; after a few the upload stops retrying by itself. */
  stops: number;
}

const AT_ONCE = 2;
const STOPPED = 'The upload stopped. It will carry on when you are back online.';
const KEEPS_STOPPING = 'The upload keeps stopping. Check your connection, then try again.';
const MAX_STOPS = 3;

class UploadStopped extends Error {}

/** Send a photo with the presigned form, reporting progress. fetch cannot report upload progress. */
function sendToStorage(
  form: UploadForm,
  photo: Blob,
  onPercent: (n: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const body = new FormData();
    for (const [key, value] of Object.entries(form.fields)) body.append(key, value);
    body.append('file', photo, 'bill.jpg');
    const request = new XMLHttpRequest();
    request.open('POST', form.url);
    request.upload.addEventListener('progress', (event) => {
      if (event.lengthComputable) onPercent(Math.round((event.loaded / event.total) * 100));
    });
    request.addEventListener('load', () => {
      if (request.status >= 200 && request.status < 300) resolve();
      else reject(new Error(`Storage refused the photo (${String(request.status)})`));
    });
    request.addEventListener('error', () => {
      reject(new UploadStopped());
    });
    request.addEventListener('abort', () => {
      reject(new UploadStopped());
    });
    request.send(body);
  });
}

type Failure = Pick<Upload, 'message' | 'existingBillId' | 'retryable'>;

function describe(error: unknown): Failure {
  if (error instanceof PhotoProblem) {
    return { message: error.message, existingBillId: null, retryable: false };
  }
  if (error instanceof ApiProblem && error.code === 'duplicate_photo') {
    const addedOn = typeof error.details.addedOn === 'string' ? error.details.addedOn : '';
    const billId = typeof error.details.billId === 'string' ? error.details.billId : null;
    const when = addedOn ? ` on ${formatDayMonth(addedOn.slice(0, 10))}` : '';
    return {
      message: `You already added this bill${when}.`,
      existingBillId: billId,
      retryable: false,
    };
  }
  if (error instanceof ApiProblem) {
    return {
      message: error.message,
      existingBillId: null,
      retryable: error.code !== 'limit_reached',
    };
  }
  return { message: 'The upload failed. Try again.', existingBillId: null, retryable: true };
}

export function UploadsProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const online = useOnline();
  const [uploads, setUploads] = useState<Upload[]>([]);
  const jobs = useRef(new Map<string, Job>());
  const running = useRef(new Set<string>());

  const update = useCallback((localId: string, change: Partial<Upload>) => {
    setUploads((list) => list.map((u) => (u.localId === localId ? { ...u, ...change } : u)));
  }, []);

  const run = useCallback(
    async (localId: string, billId: string | null) => {
      const job = jobs.current.get(localId);
      if (!job) return;
      running.current.add(localId);
      try {
        update(localId, { status: 'preparing', message: null });
        job.prepared ??= await preparePhoto(job.file);
        const { blob, width, height, sha256 } = job.prepared;
        let id = billId;
        if (!id) {
          const created = await api<CreateBillResponse>('/bills', {
            method: 'POST',
            json: { sha256, bytes: blob.size, width, height, source: job.source },
          });
          id = created.bill.billId;
          job.form = created.upload;
          update(localId, { billId: id });
          void queryClient.invalidateQueries({ queryKey: keys.billLists });
          void queryClient.invalidateQueries({ queryKey: keys.me });
        }
        if (!job.form || Date.parse(job.form.expiresAt) - Date.now() < 30_000) {
          // The earlier form expired while the upload was stopped. A new form uses no extra read.
          job.form = await api<UploadForm>(`/bills/${id}/upload-form`, { method: 'POST' });
        }
        update(localId, { status: 'uploading', percent: 0 });
        await sendToStorage(job.form, blob, (percent) => {
          update(localId, { percent });
        });
        await api(`/bills/${id}/uploaded`, { method: 'POST' });
        update(localId, { status: 'done', percent: 100 });
        jobs.current.delete(localId);
        job.stops = 0;
        void queryClient.invalidateQueries({ queryKey: keys.billLists });
      } catch (error) {
        if (error instanceof UploadStopped || (error instanceof ApiProblem && error.status === 0)) {
          job.stops += 1;
          if (job.stops >= MAX_STOPS && navigator.onLine) {
            update(localId, {
              status: 'failed',
              message: KEEPS_STOPPING,
              existingBillId: null,
              retryable: true,
            });
          } else {
            update(localId, { status: 'paused', message: STOPPED });
          }
        } else {
          update(localId, { status: 'failed', ...describe(error) });
        }
      } finally {
        running.current.delete(localId);
      }
    },
    [queryClient, update],
  );

  // Start waiting uploads, a few at a time, whenever the browser is online.
  useEffect(() => {
    if (!online) return;
    const waiting = uploads.filter(
      (u) => (u.status === 'queued' || u.status === 'paused') && !running.current.has(u.localId),
    );
    const free = AT_ONCE - running.current.size;
    for (const upload of waiting.slice(0, Math.max(0, free))) {
      void run(upload.localId, upload.billId);
    }
  }, [online, uploads, run]);

  const addPhotos = useCallback(
    (files: readonly Blob[], source: CreateBillRequest['source'] = 'upload') => {
      const added = files.map((file, index) => {
        const localId = crypto.randomUUID();
        jobs.current.set(localId, { file, source, prepared: null, form: null, stops: 0 });
        const name = file instanceof File && file.name ? file.name : `Photo ${String(index + 1)}`;
        return {
          localId,
          name,
          status: 'queued' as const,
          percent: 0,
          billId: null,
          message: null,
          existingBillId: null,
          retryable: true,
        };
      });
      setUploads((list) => [...added, ...list]);
    },
    [],
  );

  const retry = useCallback(
    (localId: string) => {
      const job = jobs.current.get(localId);
      if (job) job.stops = 0;
      update(localId, { status: 'queued', message: null });
    },
    [update],
  );

  const dismiss = useCallback((localId: string) => {
    jobs.current.delete(localId);
    setUploads((list) => list.filter((u) => u.localId !== localId));
  }, []);

  const value = useMemo<UploadsValue>(
    () => ({
      uploads,
      addPhotos,
      retry,
      dismiss,
      percentFor: (billId) => {
        const match = uploads.find((u) => u.billId === billId && u.status === 'uploading');
        return match ? match.percent : null;
      },
    }),
    [uploads, addPhotos, retry, dismiss],
  );

  return <UploadsContext value={value}>{children}</UploadsContext>;
}
