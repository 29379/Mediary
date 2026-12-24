import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { CURRENT_MEDIUM_KEY } from '../shared/ui/currentMedium.ts';
import { stubViewport } from '../shared/ui/__fixtures__/matchMedia.ts';
import { AppRoutes } from './App.tsx';
import { navTarget, SECTION_MEMORY_KEY, sectionOf } from './sectionMemory.ts';

const SECTIONS = ['/library', '/dashboards', '/import', '/covers/to-check'];

function renderAt(path: string, status = 503) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve(Response.json({ detail: 'offline' }, { status }))),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function navLink(label: string): HTMLElement {
  const nav = screen.getByRole('navigation', { name: 'Main' });
  return within(nav).getByRole('link', { name: new RegExp(label) });
}

describe('sectionOf', () => {
  it('finds the section a page belongs to', () => {
    expect(sectionOf('/library/album', SECTIONS)).toBe('/library');
    expect(sectionOf('/import/review', SECTIONS)).toBe('/import');
    expect(sectionOf('/covers/to-check', SECTIONS)).toBe('/covers/to-check');
    expect(sectionOf('/libraryx', SECTIONS)).toBeNull();
    expect(sectionOf('/entries/1', SECTIONS)).toBeNull();
  });
});

describe('navTarget', () => {
  const remembered = { '/library': '/library/album?view=v1' };

  it('goes back to the last page seen in another section', () => {
    expect(navTarget('/library', '/dashboards', remembered)).toBe('/library/album?view=v1');
    expect(navTarget('/dashboards', '/library', remembered)).toBe('/dashboards');
  });

  it('goes to the start of the section the user is in', () => {
    expect(navTarget('/library', '/library', remembered)).toBe('/library');
  });
});

describe('remembering where the user was', () => {
  it('points the Library link at the last library page from elsewhere', () => {
    stubViewport(1280);
    window.localStorage.setItem(
      SECTION_MEMORY_KEY,
      JSON.stringify({
        '/library': '/library/album',
        '/dashboards': 'https://x',
        '/wanted': '//x.example',
      }),
    );
    renderAt('/settings');

    expect(navLink('Library')).toHaveAttribute('href', '/library/album');
    // Only in-app paths are trusted from storage.
    expect(navLink('Dashboards')).toHaveAttribute('href', '/dashboards');
    expect(navLink('Wanted')).toHaveAttribute('href', '/wanted');
  });

  it('opens the library and Quick-add on the MEDIUM last worked with', async () => {
    stubViewport(1280);
    renderAt('/library/album');

    expect(window.localStorage.getItem(CURRENT_MEDIUM_KEY)).toBe('album');
    expect(JSON.parse(window.localStorage.getItem(SECTION_MEMORY_KEY) ?? '{}')).toEqual({
      '/library': '/library/album',
    });

    fireEvent.click(await screen.findByRole('link', { name: /Quick-add/ }));
    const media = await screen.findByRole('group', { name: 'Medium' });
    expect(within(media).getByRole('button', { name: /Albums/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
  });

  it('sends /library to the remembered MEDIUM', async () => {
    stubViewport(1280);
    window.localStorage.setItem(CURRENT_MEDIUM_KEY, 'film');
    renderAt('/library');

    await waitFor(() =>
      expect(JSON.parse(window.localStorage.getItem(SECTION_MEMORY_KEY) ?? '{}')).toEqual({
        '/library': '/library/film',
      }),
    );
  });
});

describe('a remembered page whose item is gone (K.26, beta round)', () => {
  it('is forgotten, and the section start opens instead of an error', async () => {
    stubViewport(1280);
    window.localStorage.setItem(
      SECTION_MEMORY_KEY,
      JSON.stringify({ '/tier-lists': '/tier-lists/gone', '/library': '/library/album' }),
    );
    renderAt('/tier-lists/gone', 404);

    await waitFor(() => {
      expect(JSON.parse(window.localStorage.getItem(SECTION_MEMORY_KEY) ?? '{}')).toEqual({
        '/library': '/library/album',
        '/tier-lists': '/tier-lists',
      });
    });
    expect(screen.queryByText(/Couldn't load the tier list:/)).not.toBeInTheDocument();
  });
});
