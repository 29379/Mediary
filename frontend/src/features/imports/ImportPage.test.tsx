import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import { jobStarted, makeJob } from '../../shared/api/__fixtures__/jobs.ts';
import { ImportPage } from './ImportPage.tsx';

function renderPage(routes: Record<string, object> = {}) {
  const api = fakeApi({ 'GET /api/import-review': [{ id: 'r-1' }, { id: 'r-2' }], ...routes });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ImportPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return api;
}

const posts = (calls: readonly FakeCall[]) => calls.filter((call) => call.method === 'POST');

const REPORT = {
  importer: 'spreadsheet',
  dry_run: true,
  read: 300,
  created: 0,
  updated: 12,
  skipped: 288,
  warnings: ['row 2025!A9: unknown platform'],
  over_cap: [],
  unmatched: [],
  counts: { 'periods created': 0 },
};

describe('ImportPage', () => {
  it('links the review queue with its count', async () => {
    renderPage();
    expect(
      await screen.findByRole('link', { name: 'Import review (2 to review)' }),
    ).toHaveAttribute('href', '/import/review');
  });

  it('runs a spreadsheet dry run with covers and shows the report', async () => {
    const api = renderPage({
      'POST /api/imports/spreadsheet': jobStarted('j-sheet'),
      'GET /api/jobs/j-sheet': makeJob({ id: 'j-sheet', result: REPORT }),
    });
    const form = screen.getByRole('form', { name: 'Spreadsheet import' });
    const file = within(form).getByRole('textbox', { name: 'File' });
    expect(file).toHaveValue('../local_files/Gaming backlog.xlsx');
    fireEvent.change(file, { target: { value: ' C:\\data\\backlog.xlsx ' } });
    fireEvent.click(within(form).getByRole('checkbox', { name: /picture as its cover/ }));
    fireEvent.click(within(form).getByRole('checkbox', { name: /Dry run/ }));
    fireEvent.click(within(form).getByRole('button', { name: 'Run dry run' }));

    expect(await screen.findByText('Dry run, nothing was saved:')).toBeInTheDocument();
    expect(screen.getByText(/read 300, created 0, updated 12, skipped 288/)).toBeInTheDocument();
    expect(screen.getByText('1 warnings')).toBeInTheDocument();
    expect(posts(api.calls)).toEqual([
      expect.objectContaining({
        path: '/api/imports/spreadsheet',
        body: { path: 'C:\\data\\backlog.xlsx', dry_run: true, covers: true },
      }),
    ]);
    expect(window.localStorage.getItem('mediary.imports.path.spreadsheet')).toBe(
      'C:\\data\\backlog.xlsx',
    );
  });

  it('shows why a Steam import failed', async () => {
    renderPage({
      'POST /api/imports/steam': jobStarted('j-steam'),
      'GET /api/jobs/j-steam': makeJob({
        id: 'j-steam',
        status: 'failed',
        message: 'no Steam key in data/config.local.toml',
      }),
    });
    const form = screen.getByRole('form', { name: 'Steam import' });
    fireEvent.click(within(form).getByRole('button', { name: 'Import' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The import failed: no Steam key in data/config.local.toml',
    );
  });

  it('imports saved pages from the picked site with its own path', async () => {
    window.localStorage.setItem('mediary.imports.path.hltb', 'C:\\pages\\hltb');
    const api = renderPage({
      'POST /api/imports/saved-pages': jobStarted('j-pages'),
      'GET /api/jobs/j-pages': makeJob({
        id: 'j-pages',
        result: { ...REPORT, importer: 'hltb', dry_run: false },
      }),
    });
    const form = screen.getByRole('form', { name: 'Saved pages import' });
    const path = within(form).getByRole('textbox', { name: 'File or folder' });
    expect(path).toHaveValue('../local_files/exports/glitchwave');
    fireEvent.change(within(form).getByRole('combobox', { name: 'Site' }), {
      target: { value: 'hltb' },
    });
    expect(path).toHaveValue('C:\\pages\\hltb');
    fireEvent.click(within(form).getByRole('button', { name: 'Import' }));

    expect(await screen.findByText('Done:')).toBeInTheDocument();
    await waitFor(() => {
      expect(posts(api.calls)).toEqual([
        expect.objectContaining({
          path: '/api/imports/saved-pages',
          body: { site: 'hltb', path: 'C:\\pages\\hltb', dry_run: false },
        }),
      ]);
    });
  });

  it('runs a generic CSV dry run first, shows its report, then imports', async () => {
    const csvReport = {
      ...REPORT,
      importer: 'csv',
      read: 6,
      created: 5,
      updated: 0,
      skipped: 1,
      warnings: ["row 3 (Heat): quality '7' is off the 0.5-5 scale"],
      unmatched: [{ row: 'csv:tv', title: 'Dark', reason: 'no metadata sources for tv yet' }],
    };
    const api = renderPage({
      'POST /api/imports/csv': jobStarted('j-csv'),
      'GET /api/jobs/j-csv': makeJob({ id: 'j-csv', result: csvReport }),
    });
    const form = screen.getByRole('form', { name: 'Generic CSV import' });
    expect(within(form).getByRole('textbox', { name: 'File' })).toHaveValue(
      '../local_files/exports/generic.csv',
    );
    expect(within(form).getByRole('checkbox', { name: /Dry run/ })).toBeChecked();
    fireEvent.change(within(form).getByRole('textbox', { name: 'File id' }), {
      target: { value: ' goodreads ' },
    });
    fireEvent.change(within(form).getByRole('combobox', { name: 'Rating scale' }), {
      target: { value: '1-10' },
    });
    fireEvent.click(within(form).getByRole('button', { name: 'Run dry run' }));

    expect(await screen.findByText('Dry run, nothing was saved:')).toBeInTheDocument();
    expect(screen.getByText(/read 6, created 5/)).toBeInTheDocument();
    expect(screen.getByText('1 unmatched rows')).toBeInTheDocument();
    expect(screen.getByText(/row 3 \(Heat\)/)).toBeInTheDocument();

    fireEvent.click(within(form).getByRole('checkbox', { name: /Dry run/ }));
    fireEvent.click(within(form).getByRole('button', { name: 'Import' }));
    await waitFor(() => {
      expect(posts(api.calls)).toHaveLength(2);
    });
    expect(posts(api.calls).map((call) => call.body)).toEqual([
      {
        path: '../local_files/exports/generic.csv',
        file_id: 'goodreads',
        scale: '1-10',
        dry_run: true,
      },
      {
        path: '../local_files/exports/generic.csv',
        file_id: 'goodreads',
        scale: '1-10',
        dry_run: false,
      },
    ]);
    expect(window.localStorage.getItem('mediary.imports.csv.fileId')).toBe('goodreads');
  });
});
