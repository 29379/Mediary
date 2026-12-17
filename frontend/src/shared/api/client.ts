// A small typed client over the generated OpenAPI schema (`npm run gen:api` → schema.ts).
import type { components, paths } from './schema.ts';

export type Schemas = components['schemas'];
export type Medium = Schemas['Medium'];
export type Status = Schemas['Status'];
export type LibraryOut = Schemas['LibraryOut'];
export type LibraryGroup = Schemas['GroupOut'];
export type LibraryItem = Schemas['LibraryItemOut'];
export type ScoreBreakdown = Schemas['BreakdownOut'];

type GetOperation<P extends keyof paths> = paths[P]['get'];
type JsonOf<Op> = Op extends { responses: { 200: { content: { 'application/json': infer T } } } }
  ? T
  : never;
type QueryOf<Op> = Op extends { parameters: { query?: infer Q } } ? Q : never;

export type ApiResponse<P extends keyof paths> = JsonOf<GetOperation<P>>;
export type ApiQuery<P extends keyof paths> = QueryOf<GetOperation<P>>;
export type LibraryQuery = NonNullable<ApiQuery<'/api/library'>>;

type QueryValue = string | number | boolean | null | undefined;

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

/** `path` plus the query string; null and undefined values are left out. */
export function buildUrl(path: string, query: object = {}): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query) as [string, QueryValue][]) {
    if (value !== null && value !== undefined) {
      params.set(key, String(value));
    }
  }
  const search = params.toString();
  return search ? `${path}?${search}` : path;
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === 'string') {
      return body.detail;
    }
  } catch {
    // Not JSON: fall back to the status line.
  }
  return `${String(response.status)} ${response.statusText}`.trim();
}

/** GET a JSON endpoint; the response type comes from the schema. */
export async function apiGet<P extends keyof paths>(
  path: P,
  query?: ApiQuery<P>,
  signal?: AbortSignal,
): Promise<ApiResponse<P>> {
  const response = await fetch(buildUrl(path, query ?? {}), {
    headers: { Accept: 'application/json' },
    signal,
  });
  if (!response.ok) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  return (await response.json()) as ApiResponse<P>;
}
