import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { type FakeCall, fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import { makeJob } from '../../shared/api/__fixtures__/jobs.ts';
import { makeEntry } from '../entry/__fixtures__/entry.ts';
import { makeHit, searchOut } from './__fixtures__/search.ts';
import { QuickAddPage } from './QuickAddPage.tsx';

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <QuickAddPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const OWNED = makeHit({ source_id: '1', title: 'Hades II', year: 2025, entry_id: 'e-owned' });

function stubApi(extra: Record<string, object> = {}) {
  return fakeApi({
    'GET /api/search': searchOut([makeHit(), OWNED], ['rawg skipped: no API key']),
    'POST /api/quick-add': () =>
      Response.json(
        { entry: makeEntry({ id: 'e-new', status: 'finished' }), job_id: 'j-1' },
        { status: 201 },
      ),
    'GET /api/jobs/*': makeJob({
      kind: 'quick-add',
      result: { cover: { status: 'fetched', message: 'new cover from steam (header)' } },
    }),
    'GET /api/library': { groups: [] },
    ...extra,
  });
}

function search(text: string) {
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search' }), {
    target: { value: text },
  });
}

describe('QuickAddPage', () => {
  it('searches, then adds a hit as done with both ratings and a note', async () => {
    const { calls } = stubApi();
    renderPage();

    search('Hades');
    const results = await screen.findByRole('list', { name: 'Search results' });
    expect(calls.find((c) => c.path === '/api/search')?.search).toBe('?medium=game&q=Hades');
    expect(screen.getByText('rawg skipped: no API key')).toBeInTheDocument();
    const [, owned] = within(results).getAllByRole('listitem');
    if (!owned) throw new Error('the owned hit is missing');
    expect(within(owned).getByRole('link', { name: 'In your library' })).toHaveAttribute(
      'href',
      '/entries/e-owned',
    );
    expect(within(owned).queryByRole('button', { name: 'Add' })).toBeNull();

    fireEvent.click(within(results).getByRole('button', { name: 'Add' }));
    const form = screen.getByRole('form', { name: 'Add' });
    expect(within(form).getByText('Hades (2018)')).toBeInTheDocument();
    fireEvent.click(within(form).getByRole('radio', { name: 'Done' }));
    fireEvent.change(within(form).getByRole('combobox', { name: 'Status' }), {
      target: { value: 'dropped' },
    });
    fireEvent.click(within(form).getByRole('button', { name: 'Quality 4.5' }));
    fireEvent.click(within(form).getByRole('button', { name: 'Enjoyment 3' }));
    fireEvent.change(within(form).getByRole('textbox', { name: 'Thoughts' }), {
      target: { value: 'Great loop.' },
    });
    fireEvent.click(within(form).getByRole('button', { name: 'Add' }));

    expect(await screen.findByText('new cover from steam (header)')).toBeInTheDocument();
    const post = calls.find((c) => c.method === 'POST');
    expect(post?.body).toMatchObject({
      medium: 'game',
      title: 'Hades',
      external_ids: { steam: '1145360', wikidata: 'Q63206035' },
      done: { status: 'dropped', quality: 4.5, enjoyment: 3, note: 'Great loop.' },
    });
    expect(screen.getByRole('link', { name: 'Open the entry' })).toHaveAttribute(
      'href',
      '/entries/e-new',
    );

    fireEvent.click(screen.getByRole('button', { name: 'Add another' }));
    expect(screen.getByRole('searchbox', { name: 'Search' })).toHaveValue('');
  });

  it('adds an entry by hand when the search finds nothing', async () => {
    const { calls } = stubApi({ 'GET /api/search': searchOut([]) });
    renderPage();

    search('P.T.');
    expect(await screen.findByText('No results for “P.T.”.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Add it by hand' }));
    const form = screen.getByRole('form', { name: 'Add' });
    expect(within(form).getByRole('textbox', { name: 'Title' })).toHaveValue('P.T.');
    fireEvent.change(within(form).getByRole('textbox', { name: 'Year' }), {
      target: { value: '14' },
    });
    expect(within(form).getByRole('button', { name: 'Add to backlog' })).toBeDisabled();
    fireEvent.change(within(form).getByRole('textbox', { name: 'Year' }), {
      target: { value: '2014' },
    });
    fireEvent.change(within(form).getByRole('combobox', { name: 'Priority' }), {
      target: { value: '1' },
    });
    fireEvent.click(within(form).getByRole('button', { name: 'Add to backlog' }));

    await screen.findByText(/Added/);
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
      medium: 'game',
      details: {},
      force: false,
      title: 'P.T.',
      polish_title: null,
      release_date: '2014-01-01',
      release_precision: 'year',
      external_ids: {},
      priority: 1,
    });
  });

  it('adds a book by hand with its author, pages and year (stage 36)', async () => {
    const { calls } = stubApi({ 'GET /api/search': searchOut([]) });
    renderPage();

    fireEvent.click(screen.getByRole('button', { name: 'Books' }));
    search('Ksiega');
    expect(await screen.findByText('No results for “Ksiega”.')).toBeInTheDocument();
    expect(calls.find((c) => c.path === '/api/search')?.search).toBe('?medium=book&q=Ksiega');
    fireEvent.click(screen.getByRole('button', { name: 'Add it by hand' }));
    const form = screen.getByRole('form', { name: 'Add' });
    // K.28: the form says why a hand-typed book may land in Import review.
    expect(within(form).getByText(/Without a year the book always goes to Import review/));
    expect(within(form).getByText(/as Open Library spells it/));
    fireEvent.change(within(form).getByRole('textbox', { name: 'Author' }), {
      target: { value: ' Jan Kowalski ' },
    });
    fireEvent.change(within(form).getByRole('textbox', { name: 'Pages' }), {
      target: { value: '40O' },
    });
    expect(within(form).getByRole('button', { name: 'Add to backlog' })).toBeDisabled();
    fireEvent.change(within(form).getByRole('textbox', { name: 'Pages' }), {
      target: { value: '400' },
    });
    fireEvent.change(within(form).getByRole('textbox', { name: 'Year' }), {
      target: { value: '2019' },
    });
    fireEvent.click(within(form).getByRole('button', { name: 'Add to backlog' }));

    await screen.findByText(/Added/);
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
      medium: 'book',
      details: { authors: ['Jan Kowalski'] },
      length: 400,
      force: false,
      title: 'Ksiega',
      polish_title: null,
      release_date: '2019-01-01',
      release_precision: 'year',
      external_ids: {},
      priority: null,
    });
  });

  it('adds a TV show by hand with its creator and total runtime (stage 38)', async () => {
    const { calls } = stubApi({ 'GET /api/search': searchOut([]) });
    renderPage();

    fireEvent.click(screen.getByRole('button', { name: 'TV' }));
    search('Local Show');
    fireEvent.click(await screen.findByRole('button', { name: 'Add it by hand' }));
    const form = screen.getByRole('form', { name: 'Add' });
    fireEvent.change(within(form).getByRole('textbox', { name: 'Creator' }), {
      target: { value: 'Anna Nowak' },
    });
    fireEvent.change(within(form).getByRole('textbox', { name: 'Total runtime (min)' }), {
      target: { value: '1080' },
    });
    fireEvent.click(within(form).getByRole('button', { name: 'Add to backlog' }));

    await screen.findByText(/Added/);
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      medium: 'tv',
      details: { creators: ['Anna Nowak'] },
      length: 1080,
      title: 'Local Show',
    });
  });

  it('asks a game typed by hand for no author or pages', async () => {
    stubApi({ 'GET /api/search': searchOut([]) });
    renderPage();

    search('P.T.');
    fireEvent.click(await screen.findByRole('button', { name: 'Add it by hand' }));
    const form = screen.getByRole('form', { name: 'Add' });
    expect(within(form).queryByRole('textbox', { name: 'Author' })).not.toBeInTheDocument();
    expect(within(form).queryByRole('textbox', { name: 'Pages' })).not.toBeInTheDocument();
    expect(within(form).queryByText(/Without a year/)).not.toBeInTheDocument();
  });

  it('links to the entry that already holds the id on a 409', async () => {
    stubApi({
      'POST /api/quick-add': () =>
        Response.json(
          { detail: { message: 'steam:1145360 is already in the library', entry_id: 'e-old' } },
          { status: 409 },
        ),
    });
    renderPage();

    search('Hades');
    const results = await screen.findByRole('list', { name: 'Search results' });
    fireEvent.click(within(results).getByRole('button', { name: 'Add' }));
    fireEvent.click(screen.getByRole('button', { name: 'Add to backlog' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('steam:1145360 is already in the library');
    expect(within(alert).getByRole('link')).toHaveAttribute('href', '/entries/e-old');
  });

  it('offers "Add anyway" when only the title matches, and resends with force', async () => {
    const { calls } = stubApi({
      'POST /api/quick-add': (call: FakeCall) =>
        (call.body as { force?: boolean }).force
          ? Response.json(
              { entry: makeEntry({ id: 'e-new', status: 'backlog' }), job_id: 'j-1' },
              { status: 201 },
            )
          : Response.json(
              {
                detail: {
                  message: 'Hades is already in the library',
                  entry_id: 'e-old',
                  by_title: true,
                },
              },
              { status: 409 },
            ),
    });
    renderPage();

    search('Hades');
    const results = await screen.findByRole('list', { name: 'Search results' });
    fireEvent.click(within(results).getByRole('button', { name: 'Add' }));
    fireEvent.click(screen.getByRole('button', { name: 'Add to backlog' }));

    const alert = await screen.findByRole('alert');
    expect(within(alert).getByRole('link')).toHaveAttribute('href', '/entries/e-old');
    fireEvent.click(within(alert).getByRole('button', { name: 'Add anyway' }));
    await waitFor(() => {
      expect(calls.filter((c) => c.path === '/api/quick-add')).toHaveLength(2);
    });
    const [first, second] = calls.filter((c) => c.path === '/api/quick-add');
    expect(first?.body).toMatchObject({ force: false });
    expect(second?.body).toMatchObject({ force: true });
  });

  it('has no "Add anyway" for an external ID match', async () => {
    stubApi({
      'POST /api/quick-add': () =>
        Response.json({ detail: { message: 'taken', entry_id: 'e-old' } }, { status: 409 }),
    });
    renderPage();

    search('Hades');
    const results = await screen.findByRole('list', { name: 'Search results' });
    fireEvent.click(within(results).getByRole('button', { name: 'Add' }));
    fireEvent.click(screen.getByRole('button', { name: 'Add to backlog' }));

    const alert = await screen.findByRole('alert');
    expect(within(alert).queryByRole('button', { name: 'Add anyway' })).toBeNull();
  });
});
