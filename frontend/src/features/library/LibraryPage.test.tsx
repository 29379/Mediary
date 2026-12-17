import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { stubViewport } from '../../shared/ui/__fixtures__/matchMedia.ts';
import { LIBRARY } from './__fixtures__/library.ts';
import { LibraryPage } from './LibraryPage.tsx';

function renderPage(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/library/:medium" element={<LibraryPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('LibraryPage', () => {
  it('loads the library for the medium and remembers the layout', async () => {
    stubViewport(1280);
    const fetchMock = vi.fn(() => Promise.resolve(Response.json(LIBRARY)));
    vi.stubGlobal('fetch', fetchMock);
    renderPage('/library/game');

    expect(await screen.findByText('4 games · sorted by Spreadsheet order')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith('/api/library?medium=game', expect.anything());
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Games' })).toHaveClass('active');
    expect(screen.getByText('Films')).toHaveAttribute('aria-disabled', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'Grid' }));
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(window.localStorage.getItem('mediary.library.layout')).toBe('grid');
  });

  it('shows the API error', async () => {
    stubViewport(1280);
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(Response.json({ detail: 'unknown view' }, { status: 404 }))),
    );
    renderPage('/library/game');

    expect(await screen.findByRole('alert')).toHaveTextContent('unknown view');
  });
});
