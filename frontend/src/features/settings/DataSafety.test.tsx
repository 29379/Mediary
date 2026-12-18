import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import type { StoredFile } from '../../shared/api/client.ts';
import { DataSafety } from './DataSafety.tsx';
import { formatSize } from './storedFiles.ts';

const OLD_BACKUP: StoredFile = {
  name: 'mediary-20261217-080000.db',
  size: 1_250_000,
  created_at: '2026-12-17T08:00:00',
};
const NEW_BACKUP: StoredFile = {
  name: 'mediary-20261218-090000.db',
  size: 1_300_000,
  created_at: '2026-12-18T09:00:00',
};
const EXPORT: StoredFile = {
  name: 'mediary-export-20261218-090500.zip',
  size: 84_000,
  created_at: '2026-12-18T09:05:00',
};

function renderDataSafety() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <DataSafety />
    </QueryClientProvider>,
  );
}

describe('DataSafety', () => {
  it('backs up now and shows the new latest backup', async () => {
    let backups = [OLD_BACKUP];
    const { calls } = fakeApi({
      'GET /api/backups': () => backups,
      'POST /api/backups': () => {
        backups = [NEW_BACKUP, OLD_BACKUP];
        return NEW_BACKUP;
      },
      'GET /api/exports': [],
    });
    renderDataSafety();

    expect(await screen.findByText(/Latest: mediary-20261217-080000\.db/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Back up now' }));

    expect(await screen.findByRole('status')).toHaveTextContent(
      'Saved mediary-20261218-090000.db.',
    );
    expect(await screen.findByText(/Latest: mediary-20261218-090000\.db/)).toHaveTextContent(
      '2 kept',
    );
    expect(calls.filter((c) => c.method === 'POST').map((c) => c.path)).toEqual(['/api/backups']);
  });

  it('exports everything and offers the download', async () => {
    let exports: StoredFile[] = [];
    fakeApi({
      'GET /api/backups': [],
      'GET /api/exports': () => exports,
      'POST /api/exports': () => {
        exports = [EXPORT];
        return EXPORT;
      },
    });
    renderDataSafety();

    expect(await screen.findByText('No backups yet.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Export everything' }));

    const status = await screen.findByRole('status');
    expect(within(status).getByRole('link', { name: EXPORT.name })).toHaveAttribute(
      'href',
      `/api/exports/${EXPORT.name}`,
    );
    const list = await screen.findByRole('list', { name: 'Exports' });
    expect(within(list).getByRole('link', { name: EXPORT.name })).toHaveAttribute('download');
  });

  it('shows a failed backup', async () => {
    fakeApi({
      'GET /api/backups': [],
      'GET /api/exports': [],
      'POST /api/backups': new Response(
        JSON.stringify({ detail: 'there is no database to back up' }),
        { status: 404, headers: { 'Content-Type': 'application/json' } },
      ),
    });
    renderDataSafety();

    fireEvent.click(await screen.findByRole('button', { name: 'Back up now' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('there is no database to back up');
  });
});

describe('formatSize', () => {
  it('uses decimal units', () => {
    expect(formatSize(999)).toBe('999 B');
    expect(formatSize(1_536)).toBe('1.5 kB');
    expect(formatSize(84_000)).toBe('84 kB');
    expect(formatSize(1_300_000)).toBe('1.3 MB');
  });
});
