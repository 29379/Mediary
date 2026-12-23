import { Component, Suspense, type ErrorInfo, type ReactNode } from 'react';

interface State {
  readonly error: Error | null;
}

/** Catches a lazy page that failed to load (or crashed) so the rest of the app keeps working:
 * the sidebar stays usable and the page offers a reload. See `lazyPage.ts`. */
export class PageErrorBoundary extends Component<{ children: ReactNode }, State> {
  override state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('Page failed to load', error, info.componentStack);
  }

  override render() {
    const { error } = this.state;
    if (error === null) {
      return this.props.children;
    }
    return (
      <section className="page" role="alert">
        <h1>This page couldn't load</h1>
        <p className="muted">
          {error.message || 'Unknown error'}. The app may have been updated since this tab opened.
        </p>
        <button
          type="button"
          onClick={() => {
            window.location.reload();
          }}
        >
          Reload
        </button>
      </section>
    );
  }
}

/** A lazily loaded page: an error boundary around a Suspense with a loading line. */
export function LazyBoundary({ children }: { children: ReactNode }) {
  return (
    <PageErrorBoundary>
      <Suspense fallback={<p className="page muted">Loading…</p>}>{children}</Suspense>
    </PageErrorBoundary>
  );
}
