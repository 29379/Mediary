import { QueryClientProvider, type QueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router';

import { ToCheckPage } from '../features/covers/index.ts';
import { EntryPage } from '../features/entry/index.ts';
import { ImportReviewPage } from '../features/import-review/index.ts';
import { LibraryPage } from '../features/library/index.ts';
import { QuickAddPage } from '../features/quick-add/index.ts';
import { SettingsPage } from '../features/settings/index.ts';
import { createQueryClient } from '../shared/api/queryClient.ts';
import { PLACEHOLDER_PAGES } from './navigation.ts';
import { MorePage, NotFoundPage, PlaceholderPage } from './Pages.tsx';
import { Shell } from './Shell.tsx';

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
        <Route path="import" element={<Navigate to="/import/review" replace />} />
        <Route path="import/review" element={<ImportReviewPage />} />
        <Route path="settings" element={<SettingsPage />} />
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
