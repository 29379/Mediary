import { QueryClientProvider, type QueryClient } from '@tanstack/react-query';
import { useEffect, useState, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router';

import { ToCheckPage } from '../features/covers/index.ts';
import { EntryPage } from '../features/entry/index.ts';
import { ImportReviewPage } from '../features/import-review/index.ts';
import { ImportPage } from '../features/imports/index.ts';
import { LibraryPage } from '../features/library/index.ts';
import { QuickAddPage } from '../features/quick-add/index.ts';
import { OverCapTrimsProvider } from '../features/entry/OverCapTrimsProvider.tsx';
import { PickPartyProvider } from '../features/pick-party/PickPartyContext.tsx';
import { PlatformsPage, SettingsPage } from '../features/settings/index.ts';
import { TierListPage, TierListsPage } from '../features/tier-lists/index.ts';
import { ShoppingPage } from '../features/shopping/index.ts';
import { WantedPage } from '../features/wanted/index.ts';
import { createQueryClient } from '../shared/api/queryClient.ts';
import { LazyBoundary } from './LazyBoundary.tsx';
import { lazyPage, listenForPreloadErrors } from './lazyPage.ts';
import { PLACEHOLDER_PAGES } from './navigation.ts';
import { MorePage, NotFoundPage, PlaceholderPage } from './Pages.tsx';
import { Shell } from './Shell.tsx';

// Dashboards and side datasets carry ECharts (most of the bundle), so they load on first visit.
const DashboardPage = lazyPage(() =>
  import('../features/dashboards/index.ts').then((m) => ({ default: m.DashboardPage })),
);
const YearInReviewPage = lazyPage(() =>
  import('../features/dashboards/index.ts').then((m) => ({ default: m.YearInReviewPage })),
);

// The friend dashboard reuses the ECharts widgets, so the Friends tab loads lazily too.
const FriendsPage = lazyPage(() =>
  import('../features/friends/index.ts').then((m) => ({ default: m.FriendsPage })),
);
const FriendPage = lazyPage(() =>
  import('../features/friends/index.ts').then((m) => ({ default: m.FriendPage })),
);

// PICK PARTY's screens load on first visit; only the provider (the party id) is in the main
// bundle, so the party survives moving around the app.
const PickPartyPage = lazyPage(() =>
  import('../features/pick-party/index.ts').then((m) => ({ default: m.PickPartyPage })),
);

const SideDatasetsPage = lazyPage(() =>
  import('../features/side-datasets/pages.ts').then((m) => ({ default: m.SideDatasetsPage })),
);
const SideDatasetPage = lazyPage(() =>
  import('../features/side-datasets/pages.ts').then((m) => ({ default: m.SideDatasetPage })),
);

function Lazy({ children }: { children: ReactNode }) {
  return <LazyBoundary>{children}</LazyBoundary>;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Navigate to="/library" replace />} />
        <Route path="library" element={<LibraryPage />} />
        <Route path="library/:medium" element={<LibraryPage />} />
        <Route path="entries/:entryId" element={<EntryPage />} />
        <Route path="covers/to-check" element={<ToCheckPage />} />
        <Route path="quick-add" element={<QuickAddPage />} />
        <Route path="import" element={<ImportPage />} />
        <Route path="import/review" element={<ImportReviewPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="settings/platforms" element={<PlatformsPage />} />
        <Route path="wanted" element={<WantedPage />} />
        <Route path="shopping" element={<ShoppingPage />} />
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
        <Route
          path="friends"
          element={
            <Lazy>
              <FriendsPage />
            </Lazy>
          }
        />
        <Route
          path="friends/:friendId"
          element={
            <Lazy>
              <FriendPage />
            </Lazy>
          }
        />
        <Route
          path="pick-party"
          element={
            <Lazy>
              <PickPartyPage />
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
  useEffect(() => listenForPreloadErrors(), []);
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <PickPartyProvider>
          <OverCapTrimsProvider>
            <AppRoutes />
          </OverCapTrimsProvider>
        </PickPartyProvider>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
