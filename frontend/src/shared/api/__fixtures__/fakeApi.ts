// A fake `fetch` for tests: routes "METHOD /path" to handlers and records every call.
import { vi } from 'vitest';

export interface FakeCall {
  readonly method: string;
  readonly path: string;
  readonly search: string;
  readonly body: unknown;
}

type Handler = (call: FakeCall) => unknown;

/** `routes` keys look like "GET /api/views"; a path segment `*` matches any value. */
export function fakeApi(routes: Record<string, Handler | object>) {
  const calls: FakeCall[] = [];
  const entries = Object.entries(routes).map(([key, handler]) => {
    const [method = '', pattern = ''] = key.split(' ');
    const regex = new RegExp(`^${pattern.replace(/\*/g, '[^/]+')}$`);
    return { method, regex, handler };
  });
  const fetchMock = vi.fn((input: string, init?: RequestInit) => {
    const url = new URL(input, 'http://test');
    const method = (init?.method ?? 'GET').toUpperCase();
    const body: unknown = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined;
    const call: FakeCall = { method, path: url.pathname, search: url.search, body };
    calls.push(call);
    const route = entries.find((r) => r.method === method && r.regex.test(url.pathname));
    if (!route) {
      return Promise.resolve(
        Response.json({ detail: `no fake for ${method} ${url.pathname}` }, { status: 404 }),
      );
    }
    const result =
      typeof route.handler === 'function' ? (route.handler as Handler)(call) : route.handler;
    return Promise.resolve(result instanceof Response ? result : Response.json(result));
  });
  vi.stubGlobal('fetch', fetchMock);
  return { fetchMock, calls };
}
