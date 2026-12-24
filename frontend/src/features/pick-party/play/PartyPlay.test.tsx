import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { RESULT_STATE, SWIPE_STATE, TIERS_STATE } from '../__fixtures__/party.ts';
import { PartyPlay } from './PartyPlay.tsx';
import type { PartyActions, PartyState } from './types.ts';

function actions(answer: PartyState): PartyActions & {
  vote: ReturnType<typeof vi.fn>;
  placeTiers: ReturnType<typeof vi.fn>;
} {
  return {
    vote: vi.fn(() => Promise.resolve(answer)),
    placeTiers: vi.fn(() => Promise.resolve(answer)),
    pngUrl: '/result.png',
  };
}

describe('the swipe screen', () => {
  it('votes with the buttons and the arrow keys, and undoes the last card', async () => {
    const after = { ...SWIPE_STATE, my_votes: { aaaaaaaaaaaa: 'yes' as const } };
    const fake = actions(after);
    const onState = vi.fn();
    const { rerender } = render(
      <PartyPlay state={SWIPE_STATE} actions={fake} onState={onState} noMatch={null} />,
    );
    expect(screen.getByRole('group', { name: 'Alpha' })).toBeInTheDocument();
    expect(screen.getByText(/Other side: 2 \/ 3 swiped/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Yes →' }));
    await waitFor(() => expect(onState).toHaveBeenCalledWith(after));
    expect(fake.vote).toHaveBeenCalledWith('aaaaaaaaaaaa', 'yes');

    rerender(<PartyPlay state={after} actions={fake} onState={onState} noMatch={null} />);
    expect(screen.getByRole('group', { name: 'Beta' })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'ArrowLeft' });
    await waitFor(() => expect(fake.vote).toHaveBeenCalledWith('bbbbbbbbbbbb', 'no'));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Undo last' })).toBeEnabled());
    fireEvent.click(screen.getByRole('button', { name: 'Undo last' }));
    await waitFor(() => expect(fake.vote).toHaveBeenLastCalledWith('bbbbbbbbbbbb', null));
  });

  it('waits for the other side once every card is voted', () => {
    const voted = {
      ...SWIPE_STATE,
      my_votes: { aaaaaaaaaaaa: 'yes', bbbbbbbbbbbb: 'no', cccccccccccc: 'no' } as const,
    };
    render(<PartyPlay state={voted} actions={actions(voted)} onState={vi.fn()} noMatch={null} />);
    expect(screen.getByText(/All swiped\. Waiting for the other side/)).toBeInTheDocument();
  });
});

describe('the tier screen', () => {
  it('places every survivor by tapping, reports progress, then is done', async () => {
    const fake = actions(TIERS_STATE);
    const onState = vi.fn();
    render(<PartyPlay state={TIERS_STATE} actions={fake} onState={onState} noMatch={null} />);
    const done = screen.getByRole('button', { name: 'Done' });
    expect(done).toBeDisabled();
    expect(screen.queryByText('Gamma')).not.toBeInTheDocument(); // not a survivor
    fireEvent.click(within(screen.getByRole('group', { name: 'Tier for Alpha' })).getByText('S'));
    expect(fake.placeTiers).toHaveBeenLastCalledWith({ aaaaaaaaaaaa: 'S' }, false);
    expect(within(screen.getByRole('list', { name: 'Tier S' })).getByText('Alpha')).toBeTruthy();
    fireEvent.click(within(screen.getByRole('group', { name: 'Tier for Beta' })).getByText('B'));
    expect(done).toBeEnabled();
    fireEvent.click(done);
    await waitFor(() =>
      expect(fake.placeTiers).toHaveBeenLastCalledWith(
        { aaaaaaaaaaaa: 'S', bbbbbbbbbbbb: 'B' },
        true,
      ),
    );
    await waitFor(() => expect(onState).toHaveBeenCalled());
  });

  it('gives every tile a drag grip, as on Tier lists (global observation 1)', () => {
    render(
      <PartyPlay
        state={TIERS_STATE}
        actions={actions(TIERS_STATE)}
        onState={vi.fn()}
        noMatch={null}
      />,
    );
    const tray = screen.getByRole('list', { name: 'To place' });
    expect(within(tray).getByRole('button', { name: 'Drag Alpha' })).toHaveAttribute(
      'aria-roledescription',
      'draggable',
    );
    expect(within(tray).getByRole('button', { name: 'Drag Beta' })).toBeInTheDocument();
  });
});

describe('the result', () => {
  it('shows the joint tier list from the payload and offers the PNG', () => {
    render(
      <PartyPlay
        state={RESULT_STATE}
        actions={actions(RESULT_STATE)}
        onState={vi.fn()}
        noMatch={null}
        afterResult={<button type="button">Finish party</button>}
      />,
    );
    expect(within(screen.getByRole('list', { name: 'Tier S' })).getByText('Beta')).toBeTruthy();
    expect(within(screen.getByRole('list', { name: 'Tier B' })).getByText('Alpha')).toBeTruthy();
    expect(screen.queryByRole('list', { name: 'Tier A' })).not.toBeInTheDocument(); // empty
    expect(screen.getByRole('link', { name: 'Save PNG' })).toHaveAttribute('href', '/result.png');
    expect(screen.getByRole('button', { name: 'Finish party' })).toBeInTheDocument();
  });

  it('shows a single survivor as one S tile, and no match with its action', () => {
    const single = { ...RESULT_STATE, result: [{ tier: 'S' as const, items: ['aaaaaaaaaaaa'] }] };
    const { unmount } = render(
      <PartyPlay state={single} actions={actions(single)} onState={vi.fn()} noMatch={null} />,
    );
    expect(
      within(screen.getByRole('list', { name: 'Tier S' })).getAllByRole('listitem'),
    ).toHaveLength(1);
    unmount();
    const none = { ...SWIPE_STATE, phase: 'no_match' as const };
    render(
      <PartyPlay
        state={none}
        actions={actions(none)}
        onState={vi.fn()}
        noMatch={<button type="button">New set</button>}
      />,
    );
    expect(screen.getByRole('heading', { name: 'No match' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'New set' })).toBeInTheDocument();
  });
});
