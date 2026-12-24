import { config } from '../app/config';
import type { ApiError } from './types';

/** An error the API sent back, or a network failure (status 0), in plain words. */
export class ApiProblem extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Readonly<Record<string, unknown>> = {},
  ) {
    super(message);
    this.name = 'ApiProblem';
  }
}

const NETWORK_MESSAGE = 'We could not reach Receipt Lens. Check your connection and try again.';

type TokenSource = () => Promise<string | null>;
let tokenSource: TokenSource = () => Promise.resolve(null);
let onUnauthorised: () => void = () => undefined;

/** The session module tells the client how to get a fresh access token. */
export function connectSession(source: TokenSource, unauthorised: () => void): void {
  tokenSource = source;
  onUnauthorised = unauthorised;
}

function isApiError(value: unknown): value is ApiError {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as ApiError).code === 'string' &&
    typeof (value as ApiError).message === 'string'
  );
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE';
  json?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

async function send(path: string, options: RequestOptions, accept: string): Promise<Response> {
  const headers = new Headers(options.headers);
  headers.set('Accept', accept);
  const token = await tokenSource();
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const init: RequestInit = { method: options.method ?? 'GET', headers };
  if (options.signal) init.signal = options.signal;
  if (options.json !== undefined) {
    headers.set('Content-Type', 'application/json');
    init.body = JSON.stringify(options.json);
  }
  let response: Response;
  try {
    response = await fetch(`${config.apiBase}${path}`, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiProblem(0, 'network', NETWORK_MESSAGE);
  }
  if (!response.ok) await raise(response);
  return response;
}

async function raise(response: Response): Promise<never> {
  const body: unknown = await response.json().catch(() => null);
  if (response.status === 401) onUnauthorised();
  if (isApiError(body)) {
    throw new ApiProblem(response.status, body.code, body.message, body.details ?? {});
  }
  throw new ApiProblem(
    response.status,
    'unexpected',
    'Something went wrong on our side. Try again in a minute.',
  );
}

/** Call the API and return its JSON body. */
export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await send(path, options, 'application/json');
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** Call the API and return the body as a file, for the CSV export. */
export async function apiFile(path: string): Promise<Blob> {
  const response = await send(path, {}, 'text/csv');
  return response.blob();
}
