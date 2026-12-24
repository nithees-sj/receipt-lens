/**
 * Photos are shrunk and re-saved as JPEG in the browser before upload. This
 * keeps uploads small and fast and drops location data, because re-encoding
 * writes only pixels. Very long bills keep enough width to stay readable.
 */

export const LONG_SIDE = 2000;
export const TALL_RATIO = 2.5;
export const TALL_SHORT_SIDE = 800;
export const TALL_LONG_SIDE = 4000;
export const MAX_BYTES = 8 * 1024 * 1024;
const QUALITIES = [0.85, 0.75, 0.65] as const;

export interface PreparedPhoto {
  blob: Blob;
  width: number;
  height: number;
  /** SHA-256 of the original file, so the same photo is recognised before upload. */
  sha256: string;
}

export class PhotoProblem extends Error {
  override name = 'PhotoProblem';
}

/** Pick the size to save a photo at. Never makes a photo bigger. */
export function targetSize(width: number, height: number): { width: number; height: number } {
  const long = Math.max(width, height);
  const short = Math.min(width, height);
  let scale = Math.min(1, LONG_SIDE / long);
  if (long / short > TALL_RATIO) {
    // A long bill shrunk to 2,000 px would be too narrow to read.
    const keepShort = Math.min(1, TALL_SHORT_SIDE / short);
    scale = Math.min(Math.max(scale, keepShort), TALL_LONG_SIDE / long, 1);
  }
  return { width: Math.round(width * scale), height: Math.round(height * scale) };
}

async function sha256Hex(data: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', data);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, '0')).join('');
}

async function decode(file: Blob): Promise<ImageBitmap> {
  try {
    return await createImageBitmap(file, { imageOrientation: 'from-image' });
  } catch {
    throw new PhotoProblem(
      'This file is not a photo this browser can open. Save it as a JPEG or PNG and try again.',
    );
  }
}

export async function preparePhoto(file: Blob): Promise<PreparedPhoto> {
  const sha256 = await sha256Hex(await file.arrayBuffer());
  const bitmap = await decode(file);
  const size = targetSize(bitmap.width, bitmap.height);
  const canvas = new OffscreenCanvas(size.width, size.height);
  const context = canvas.getContext('2d');
  if (!context) throw new PhotoProblem('This browser cannot prepare photos. Try another browser.');
  context.drawImage(bitmap, 0, 0, size.width, size.height);
  bitmap.close();
  for (const quality of QUALITIES) {
    const blob = await canvas.convertToBlob({ type: 'image/jpeg', quality });
    if (blob.size <= MAX_BYTES) return { blob, ...size, sha256 };
  }
  throw new PhotoProblem('This photo is too large even after shrinking. Try a smaller photo.');
}
