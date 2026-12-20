import { QueryClientProvider, type QueryClient } from '@tanstack/react-query';
import { lazy, Suspense, useState, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router';

import { ToCheckPage } from '../features/covers/index.ts';
import { EntryPage } from '../features/entry/index.ts';
import { ImportReviewPage } from '../features/import-review/index.ts';
import { ImportPage } from '../features/imports/index.ts';
import { LibraryPage } from '../features/library/index.ts';
import { QuickAddPage } from '../features/quick-add/index.ts';
import { SettingsPage } from '../features/settings/index.ts';
import { TierListPage, TierListsPage } from '../features/tier-lists/index.ts';
import { createQueryClient } from '../shared/api/queryClient.ts';
import { PLACEHOLDER_PAGES } from './navigation.ts';
import { MorePage, NotFoundPage, PlaceholderPage } from './Pages.tsx';
import { Shell } from './Shell.tsx';

// Dashboards and side datasets carry ECharts (most of the bundle), so they load on first visit.
const DashboardPage = lazy(() =>
  import('../features/dashboards/index.ts').then((m) => ({ default: m.DashboardPage })),
);
const YearInReviewPage = lazy(() =>
  import('../features/dashboards/index.ts').then((m) => ({ default: m.YearInReviewPage })),
);

const SideDatasetsPage = lazy(() =>
  import('../features/side-datasets/pages.ts').then((m) => ({ default: m.SideDatasetsPage })),
);
const SideDatasetPage = lazy(() =>
  import('../features/side-datasets/pages.ts').then((m) => ({ default: m.SideDatasetPage })),
);

function Lazy({ children }: { children: ReactNode }) {
  return <Suspense fallback={<p className="page muted">Loading…</p>}>{children}</Suspense>;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Navigate to="/library" replace />} />
        <Route path="library" element={<Navigate to="/library/game" replace />} />
        <Route path="library/:medium" element={<LibraryPage />} />
        <Route path="entries/:entryId" element={<EntryPage />} />
        <Route path="covers/to-check" element={<ToCheckPage />} />
        <Route path="quick-add" element={<QuickAddPage />} />
        <Route path="import" element={<ImportPage />} />
        <Route path="import/review" element={<ImportReviewPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="tier-lists" element={<TierListsPage />} />
        <Route path="tier-lists/:listId" element={<TierListPage />} />
        <Route
          path="dashboards"
          element={
            <Lazy>
              <DashboardPage />
            </Lazy>
          }
        />
        <Route
          path="dashboards/year-in-review/:period?"
          element={
            <Lazy>
              <YearInReviewPage />
            </Lazy>
          }
        />
        <Route
          path="side-datasets"
          element={
            <Lazy>
              <SideDatasetsPage />
            </Lazy>
          }
        />
        <Route
          path="side-datasets/:datasetId"
          element={
            <Lazy>
              <SideDatasetPage />
            </Lazy>
          }
        />
        {PLACEHOLDER_PAGES.map((page) => (
          <Route
            key={page.path}
            path={page.path}
            element={<PlaceholderPage title={page.title} />}
          />
        ))}
        <Route path="more" element={<MorePage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

export function App({ queryClient }: { queryClient?: QueryClient }) {
  const [client] = useState(() => queryClient ?? createQueryClient());
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
