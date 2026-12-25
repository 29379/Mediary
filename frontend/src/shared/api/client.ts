// A small typed client over the generated OpenAPI schema (`npm run gen:api` → schema.ts).
import type { components, paths } from './schema.ts';

export type Schemas = components['schemas'];
export type Medium = Schemas['Medium'];
export type Status = Schemas['Status'];
export type LibraryOut = Schemas['LibraryOut'];
export type LibraryGroup = Schemas['GroupOut'];
export type LibraryItem = Schemas['LibraryItemOut'];
export type ScoreBreakdown = Schemas['BreakdownOut'];
export type EntryOut = Schemas['EntryOut'];
export type WorkOut = Schemas['WorkOut'];
export type WorkPatch = Schemas['WorkPatch'];
export type ViewOut = Schemas['ViewOut'];
export type ViewIn = Schemas['ViewIn'];
export type ViewLayout = Schemas['ViewLayout'];
export type PolicyOut = Schemas['PolicyOut'];
export type SortPolicyConfig = Schemas['SortPolicyConfig'];
export type GroupRule = Schemas['GroupRule'];
export type SortKey = Schemas['SortKey'];
export type SortField = Schemas['SortField'];
export type ScoreWeights = Schemas['ScoreWeights'];
export type HofTier = Schemas['HofTier'];
export type SessionOut = Schemas['SessionOut'];
export type SessionIn = Schemas['SessionIn'];
export type DatePrecision = Schemas['DatePrecision'];
export type CopyOut = Schemas['CopyOut'];
export type CopyFormat = Schemas['CopyFormat'];
export type WantLineOut = Schemas['WantLineOut'];
export type WantBrief = Schemas['WantBriefOut'];
export type PlatformKind = Schemas['PlatformKind'];
export type HardwareState = Schemas['HardwareState'];
export type PlatformIn = Schemas['PlatformIn'];
export type PlatformPatch = Schemas['PlatformPatch'];
export type WantedOut = Schemas['WantedOut'];
export type WantedSort = Schemas['WantedSort'];
export type ShoppingOut = Schemas['ShoppingOut'];
export type ShopOut = Schemas['ShopOut'];
export type ShoppingItemOut = Schemas['ShoppingItemOut'];
export type PriceOfferOut = Schemas['PriceOfferOut'];
export type HofOut = Schemas['HofOut'];
export type PeriodListOut = Schemas['PeriodListOut'];
export type HofConflict = Schemas['HofConflict'];
export type OverCapPeriod = Schemas['OverCapPeriodOut'];
export type SessionUpdateOut = Schemas['SessionUpdateOut'];
export type HofItemOut = Schemas['HofItemOut'];
export type PeriodOut = Schemas['PeriodOut'];
export type PlatformOut = Schemas['PlatformOut'];
export type CoverOut = Schemas['CoverOut'];
export type CandidateOut = Schemas['CandidateOut'];
export type ToCheckOut = Schemas['ToCheckOut'];
export type JobOut = Schemas['JobOut'];
export type JobStarted = Schemas['JobStarted'];
export type SearchHit = Schemas['SearchHitOut'];
export type SearchOut = Schemas['SearchOut'];
export type QuickAddIn = Schemas['QuickAddIn'];
export type QuickAddOut = Schemas['QuickAddOut'];
export type ReviewItem = Schemas['ReviewItemOut'];
export type TidySession = Schemas['TidySessionOut'];
export type Resolution = Schemas['Resolution'];
export type Preferences = Schemas['Preferences'];
/** A DELETED ENTRY (stage 48): Settings → Deleted by you. */
export type DeletedEntry = Schemas['DeletedEntryOut'];
export type TitleFirst = Schemas['TitleFirst'];
export type PeriodMode = Schemas['PeriodMode'];
export type WidgetKind = Schemas['WidgetKind'];
export type WidgetConfig = Schemas['WidgetConfig'];
export type SavedDashboard = Schemas['DashboardOut'];
export type DashItem = Schemas['ItemOut'];
export type CountsOut = Schemas['CountsOut'];
export type CountRow = Schemas['CountRowOut'];
export type DistributionsOut = Schemas['DistributionsOut'];
export type ScatterOut = Schemas['ScatterOut'];
export type HallOfFameOut = Schemas['HallOfFameOut'];
export type TopByYearOut = Schemas['TopByYearOut'];
export type PeriodFavouritesOut = Schemas['PeriodFavouritesOut'];
export type YearInReviewOut = Schemas['YearInReviewOut'];
export type StoredFile = Schemas['StoredFile'];
export type SideDatasetSummary = Schemas['SideDatasetSummaryOut'];
export type SideDataset = Schemas['SideDatasetOut'];
export type SideSubject = Schemas['SideSubjectOut'];
export type SideItem = Schemas['SideItemOut'];
export type SideItemIn = Schemas['SideItemIn'];
export type SideItemPatch = Schemas['SideItemPatch'];
export type SideDictionaryEntry = Schemas['SideDictionaryEntry'];
export type DatasetParameters = Schemas['DatasetParameters'];
export type SideItemChange = Schemas['ItemChange'];
export type SideStats = Schemas['SideDatasetStats'];
export type SidePerspective = Schemas['SidePerspective'];
export type SideSummaryStats = Schemas['SideSummaryStats'];
export type SideRanking = Schemas['SideRanking'];
export type SideCountSummary = Schemas['SideCountSummary'];
export type SideExplorer = Schemas['SideExplorer'];

type GetOperation<P extends keyof paths> = paths[P]['get'];
type JsonOf<Op> = Op extends { responses: { 200: { content: { 'application/json': infer T } } } }
  ? T
  : Op extends { responses: { 201: { content: { 'application/json': infer T } } } }
    ? T
    : Op extends { responses: { 202: { content: { 'application/json': infer T } } } }
      ? T
      : never;
type QueryOf<Op> = Op extends { parameters: { query?: infer Q } } ? Q : never;

export type ApiResponse<P extends keyof paths> = JsonOf<GetOperation<P>>;
export type ApiQuery<P extends keyof paths> = QueryOf<GetOperation<P>>;
export type LibraryQuery = NonNullable<ApiQuery<'/api/library'>>;

type QueryValue = string | number | boolean | null | undefined;

export class ApiError extends Error {
  readonly status: number;
  /** The server's `detail` as sent (a string, validation errors, or a structured object). */
  readonly detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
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

function detailMessage(detail: unknown): string | null {
  if (typeof detail === 'string') {
    return detail;
  }
  if (Array.isArray(detail)) {
    // FastAPI validation errors: [{loc, msg, type}, …].
    const messages = (detail as { msg?: unknown }[])
      .map((error) => error.msg)
      .filter((msg): msg is string => typeof msg === 'string');
    return messages.length > 0 ? messages.join('; ') : null;
  }
  if (typeof detail === 'object' && detail !== null) {
    // Structured details (e.g. a HALL OF FAME conflict) carry a `message`.
    const message = (detail as { message?: unknown }).message;
    return typeof message === 'string' ? message : null;
  }
  return null;
}

async function apiError(response: Response): Promise<ApiError> {
  const statusLine = `${String(response.status)} ${response.statusText}`.trim();
  try {
    const body = (await response.json()) as { detail?: unknown };
    return new ApiError(response.status, detailMessage(body.detail) ?? statusLine, body.detail);
  } catch {
    // Not JSON: fall back to the status line.
    return new ApiError(response.status, statusLine);
  }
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
    throw await apiError(response);
  }
  return (await response.json()) as ApiResponse<P>;
}

type Method = 'get' | 'post' | 'put' | 'patch' | 'delete';
type Operation<P extends keyof paths, M extends Method> = paths[P][M];
type PathParamsOf<Op> = Op extends { parameters: { path: infer X } } ? X : undefined;
type BodyOf<Op> = Op extends {
  requestBody?: { content: { 'application/json': infer B } };
}
  ? B
  : undefined;

export interface RequestOptions<Op> {
  readonly params?: PathParamsOf<Op>;
  readonly query?: QueryOf<Op>;
  readonly body?: BodyOf<Op>;
  readonly signal?: AbortSignal;
}

/** Fill `{name}` placeholders of a path template, URL-encoded. */
export function fillPath(template: string, params: object = {}): string {
  return template.replace(/\{(\w+)\}/g, (_match, name: string) => {
    const value = (params as Record<string, unknown>)[name];
    if (value === undefined || value === null) {
      throw new Error(`Missing path parameter ${name} for ${template}`);
    }
    return encodeURIComponent(String(value as string | number));
  });
}

/** Any method on a path template; path params, query, body and response types come from the schema. */
export async function apiRequest<P extends keyof paths, M extends Method>(
  method: M,
  path: P,
  options: RequestOptions<Operation<P, M>> = {},
): Promise<JsonOf<Operation<P, M>>> {
  const url = buildUrl(fillPath(path, options.params ?? {}), options.query ?? {});
  const hasBody = options.body !== undefined;
  const response = await fetch(url, {
    method: method.toUpperCase(),
    headers: hasBody
      ? { Accept: 'application/json', 'Content-Type': 'application/json' }
      : { Accept: 'application/json' },
    body: hasBody ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  if (response.status === 204) {
    return undefined as JsonOf<Operation<P, M>>;
  }
  return (await response.json()) as JsonOf<Operation<P, M>>;
}

/** POST raw bytes (an uploaded or pasted image) as the request body; no multipart. */
export async function apiUpload<P extends keyof paths>(
  path: P,
  params: PathParamsOf<Operation<P, 'post'>>,
  body: Blob,
): Promise<JsonOf<Operation<P, 'post'>>> {
  const response = await fetch(fillPath(path, params ?? {}), {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      'Content-Type': body.type || 'application/octet-stream',
    },
    body,
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return (await response.json()) as JsonOf<Operation<P, 'post'>>;
}
export type FriendOut = Schemas['FriendOut'];
export type FriendWorkOut = Schemas['FriendWorkOut'];
export type FriendLibraryItem = Schemas['FriendLibraryItemOut'];
export type FriendComparison = Schemas['ComparisonOut'];
