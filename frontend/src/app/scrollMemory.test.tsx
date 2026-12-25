import { act, render, screen } from '@testing-library/react';
import { MemoryRouter, useNavigate } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { restoreScroll, useScrollMemory } from './scrollMemory.ts';

let height = 5000;

function scrollWindow(y: number) {
  Object.defineProperty(window, 'scrollY', { value: y, configurable: true });
  window.dispatchEvent(new Event('scroll'));
}

function Harness() {
  useScrollMemory();
  const navigate = useNavigate();
  return (
    <>
      <button type="button" onClick={() => void navigate('/entries/e-1')}>
        open
      </button>
      <button type="button" onClick={() => void navigate(-1)}>
        back
      </button>
    </>
  );
}

describe('scrollMemory', () => {
  let scrollTo: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    height = 5000;
    Object.defineProperty(document.documentElement, 'scrollHeight', {
      get: () => height,
      configurable: true,
    });
    Object.defineProperty(window, 'innerHeight', { value: 800, configurable: true });
    scrollTo = vi.fn();
    window.scrollTo = scrollTo as unknown as typeof window.scrollTo;
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('starts a pushed page at the top and restores the position on back', () => {
    render(
      <MemoryRouter initialEntries={['/library/game']}>
        <Harness />
      </MemoryRouter>,
    );
    scrollWindow(2400);
    act(() => {
      screen.getByText('open').click();
    });
    expect(scrollTo).toHaveBeenLastCalledWith(0, 0);
    scrollWindow(100); // the entry page's own position

    act(() => {
      screen.getByText('back').click();
    });
    expect(scrollTo).toHaveBeenLastCalledWith(0, 2400);
    expect(JSON.parse(window.sessionStorage.getItem('mediary.scroll') ?? '{}')).toMatchObject({
      default: 2400,
    });
  });

  it('retries while the page grows and stops on user input', () => {
    vi.useFakeTimers();
    height = 1000; // the data isn't there yet: 200 px reachable
    const stop = restoreScroll(3000);
    expect(scrollTo).toHaveBeenLastCalledWith(0, 200);
    height = 5000;
    vi.advanceTimersByTime(60);
    expect(scrollTo).toHaveBeenLastCalledWith(0, 3000);
    const calls = scrollTo.mock.calls.length;
    vi.advanceTimersByTime(500);
    expect(scrollTo.mock.calls.length).toBe(calls); // reached: no more attempts
    stop();

    height = 1000;
    restoreScroll(3000);
    window.dispatchEvent(new Event('wheel'));
    const afterInput = scrollTo.mock.calls.length;
    vi.advanceTimersByTime(500);
    expect(scrollTo.mock.calls.length).toBe(afterInput);
  });

  it('gives up after the timeout', () => {
    vi.useFakeTimers();
    height = 1000;
    restoreScroll(3000, 200);
    vi.advanceTimersByTime(1000);
    const calls = scrollTo.mock.calls.length;
    vi.advanceTimersByTime(1000);
    expect(scrollTo.mock.calls.length).toBe(calls);
  });
});
