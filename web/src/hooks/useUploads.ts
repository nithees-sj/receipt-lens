import { createContext, use } from 'react';
import type { CreateBillRequest } from '../api/types';

export type UploadStatus = 'queued' | 'preparing' | 'uploading' | 'paused' | 'failed' | 'done';

export interface Upload {
  localId: string;
  name: string;
  status: UploadStatus;
  /** Share of the photo sent so far, from 0 to 100. */
  percent: number;
  billId: string | null;
  message: string | null;
  /** For a repeat photo, the bill it repeats. */
  existingBillId: string | null;
  /** False when trying the same photo again cannot help, such as a used-up limit. */
  retryable: boolean;
}

export interface UploadsValue {
  uploads: Upload[];
  addPhotos: (files: readonly Blob[], source?: CreateBillRequest['source']) => void;
  retry: (localId: string) => void;
  dismiss: (localId: string) => void;
  percentFor: (billId: string) => number | null;
}

export const UploadsContext = createContext<UploadsValue | null>(null);

export function useUploads(): UploadsValue {
  const value = use(UploadsContext);
  if (!value) throw new Error('useUploads must be used inside UploadsProvider');
  return value;
}
