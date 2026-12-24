// The SHOPPING LIST page (stage 32, README §5): SHOPS with a budget and what is left of it, and
// the items with their PRICE OFFERS per SHOP, each with a "buy" mark. Items are added from the
// Wanted page (want lines, wanted hardware) or here by name.
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router';

import {
  apiRequest,
  type PlatformOut,
  type ShopOut,
  type ShoppingItemOut,
  type WantedOut,
} from '../../shared/api/client.ts';
import { PLATFORMS_KEY, WANTED_KEY } from '../../shared/api/queryKeys.ts';
import { wantedHardware } from '../wanted/wantedFilters.ts';
import {
  formatAmount,
  linkableLines,
  offersAt,
  onTheList,
  parseAmount,
  remainingTone,
  wantLineLabel,
} from './shopping.ts';
import { useShopping, useShoppingWrite } from './shoppingApi.ts';
import './shopping.css';

type Write = ReturnType<typeof useShoppingWrite>;

const EMPTY_PLATFORMS: readonly PlatformOut[] = [];
const EMPTY_WANTED: readonly WantedOut[] = [];

/** Links an item the sheet import left unlinked (e.g. a title two entries share) to a want
 * line (K.24, beta round). A wanted entry without a want line gets one on its page first. */
function LinkPicker({
  item,
  lines,
  write,
}: {
  item: ShoppingItemOut;
  lines: readonly WantedOut[];
  write: Write;
}) {
  return (
    <select
      aria-label={`Link ${item.label} to a want line`}
      value=""
      disabled={write.isPending || lines.length === 0}
      onChange={(event) => {
        const lineId = event.target.value;
        if (lineId) {
          write.mutate(() =>
            apiRequest('patch', '/api/shopping/items/{item_id}', {
              params: { item_id: item.id },
              body: { want_line_id: lineId },
            }),
          );
        }
      }}
    >
      <option value="">{lines.length === 0 ? 'No want lines to link' : 'Link to…'}</option>
      {lines.map((line) => (
        <option key={line.line_id} value={line.line_id}>
          {wantLineLabel(line)}
        </option>
      ))}
    </select>
  );
}

/** An amount input that commits a valid amount on blur / Enter; with `allowEmpty`, empty = none. */
function AmountInput({
  label,
  value,
  disabled,
  onCommit,
  allowEmpty = false,
}: {
  label: string;
  value: number | null;
  disabled: boolean;
  onCommit: (minor: number | null) => void;
  allowEmpty?: boolean;
}) {
  const shown = value === null ? '' : formatAmount(value);
  const [draft, setDraft] = useState(shown);
  const commit = () => {
    const text = draft.trim();
    if (text === '' && allowEmpty) {
      if (value !== null) {
        onCommit(null);
      }
      return;
    }
    const parsed = parseAmount(text);
    if (parsed === null || parsed === value) {
      setDraft(shown);
    } else {
      onCommit(parsed);
    }
  };
  return (
    <input
      aria-label={label}
      className="amount"
      inputMode="decimal"
      value={draft}
      disabled={disabled}
      placeholder={allowEmpty ? 'none' : undefined}
      onChange={(event) => {
        setDraft(event.target.value);
      }}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === 'Enter') {
          commit();
        }
      }}
    />
  );
}

function Shops({ shops, write }: { shops: readonly ShopOut[]; write: Write }) {
  const [name, setName] = useState('');
  const [budget, setBudget] = useState('');
  const budgetValue = budget.trim() === '' ? null : parseAmount(budget);
  const canAdd = name.trim() !== '' && (budget.trim() === '' || budgetValue !== null);
  return (
    <section aria-labelledby="shopping-shops">
      <h2 id="shopping-shops">Shops</h2>
      {shops.length > 0 && (
        <table className="shopping-table">
          <thead>
            <tr>
              <th scope="col">Shop</th>
              <th scope="col" className="numeric">
                Budget
              </th>
              <th scope="col" className="numeric">
                To buy
              </th>
              <th scope="col" className="numeric">
                Remaining
              </th>
              <th scope="col">
                <span className="visually-hidden">Delete</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {shops.map((shop) => (
              <tr key={shop.id}>
                <th scope="row">{shop.name}</th>
                <td className="numeric">
                  <AmountInput
                    key={String(shop.budget)}
                    label={`Budget of ${shop.name}`}
                    value={shop.budget}
                    allowEmpty
                    disabled={write.isPending}
                    onCommit={(minor) => {
                      write.mutate(() =>
                        apiRequest('patch', '/api/shopping/shops/{shop_id}', {
                          params: { shop_id: shop.id },
                          body: { budget: minor },
                        }),
                      );
                    }}
                  />
                </td>
                <td className="numeric">{formatAmount(shop.spent)}</td>
                <td className={`numeric remaining-${remainingTone(shop)}`}>
                  {shop.remaining === null ? '—' : formatAmount(shop.remaining)}
                </td>
                <td>
                  <button
                    type="button"
                    className="danger"
                    disabled={write.isPending}
                    title="Deletes the shop and its offers; the items stay"
                    onClick={() => {
                      write.mutate(() =>
                        apiRequest('delete', '/api/shopping/shops/{shop_id}', {
                          params: { shop_id: shop.id },
                        }),
                      );
                    }}
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <form
        className="shopping-add"
        aria-label="Add a shop"
        onSubmit={(event) => {
          event.preventDefault();
          if (canAdd) {
            write.mutate(() =>
              apiRequest('post', '/api/shopping/shops', {
                body: { name: name.trim(), budget: budgetValue },
              }),
            );
            setName('');
            setBudget('');
          }
        }}
      >
        <input
          aria-label="New shop name"
          placeholder="Shop (e.g. CEX)"
          value={name}
          maxLength={80}
          onChange={(event) => {
            setName(event.target.value);
          }}
        />
        <input
          aria-label="New shop budget"
          className="amount"
          inputMode="decimal"
          placeholder="Budget"
          value={budget}
          onChange={(event) => {
            setBudget(event.target.value);
          }}
        />
        <button type="submit" disabled={write.isPending || !canAdd}>
          Add shop
        </button>
      </form>
    </section>
  );
}

function AddOffer({
  item,
  shops,
  write,
}: {
  item: ShoppingItemOut;
  shops: readonly ShopOut[];
  write: Write;
}) {
  const [shopId, setShopId] = useState('');
  const [price, setPrice] = useState('');
  const chosen = shops.some((shop) => shop.id === shopId) ? shopId : (shops[0]?.id ?? '');
  const value = parseAmount(price);
  return (
    <form
      className="add-offer"
      aria-label={`Add an offer for ${item.label}`}
      onSubmit={(event) => {
        event.preventDefault();
        if (value !== null && chosen !== '') {
          write.mutate(() =>
            apiRequest('post', '/api/shopping/items/{item_id}/offers', {
              params: { item_id: item.id },
              body: { shop_id: chosen, price: value, buy: false },
            }),
          );
          setPrice('');
        }
      }}
    >
      <select
        aria-label={`Shop for ${item.label}`}
        value={chosen}
        onChange={(event) => {
          setShopId(event.target.value);
        }}
      >
        {shops.map((shop) => (
          <option key={shop.id} value={shop.id}>
            {shop.name}
          </option>
        ))}
      </select>
      <input
        aria-label={`Price for ${item.label}`}
        className="amount"
        inputMode="decimal"
        placeholder="Price"
        value={price}
        onChange={(event) => {
          setPrice(event.target.value);
        }}
      />
      <button type="submit" disabled={write.isPending || value === null || chosen === ''}>
        Add offer
      </button>
    </form>
  );
}

function ItemRow({
  item,
  shops,
  lines,
  write,
}: {
  item: ShoppingItemOut;
  shops: readonly ShopOut[];
  lines: readonly WantedOut[];
  write: Write;
}) {
  const unlinked = item.want_line_id === null && item.platform_id === null;
  return (
    <tr>
      <th scope="row">
        {item.entry_id ? <Link to={`/entries/${item.entry_id}`}>{item.label}</Link> : item.label}
        {item.platform_name && <span className="muted"> · {item.platform_name}</span>}
        {item.platform_id && <span className="badge">Hardware</span>}
        {unlinked && (
          <>
            {' '}
            <LinkPicker item={item} lines={lines} write={write} />
          </>
        )}
      </th>
      {shops.map((shop) => (
        <td key={shop.id}>
          <ul className="offer-list">
            {offersAt(item, shop.id).map((offer) => (
              <li key={offer.id}>
                <AmountInput
                  key={offer.price}
                  label={`${shop.name} price of ${item.label}`}
                  value={offer.price}
                  disabled={write.isPending}
                  onCommit={(minor) => {
                    write.mutate(() =>
                      apiRequest('patch', '/api/shopping/offers/{offer_id}', {
                        params: { offer_id: offer.id },
                        body: { price: minor },
                      }),
                    );
                  }}
                />
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={offer.buy}
                    disabled={write.isPending}
                    onChange={(event) => {
                      const buy = event.target.checked;
                      write.mutate(() =>
                        apiRequest('patch', '/api/shopping/offers/{offer_id}', {
                          params: { offer_id: offer.id },
                          body: { buy },
                        }),
                      );
                    }}
                  />
                  Buy
                </label>
                <button
                  type="button"
                  className="link-button"
                  aria-label={`Remove ${shop.name} offer of ${formatAmount(offer.price)} for ${item.label}`}
                  disabled={write.isPending}
                  onClick={() => {
                    write.mutate(() =>
                      apiRequest('delete', '/api/shopping/offers/{offer_id}', {
                        params: { offer_id: offer.id },
                      }),
                    );
                  }}
                >
                  ✕
                </button>
              </li>
            ))}
          </ul>
        </td>
      ))}
      <td>{shops.length > 0 && <AddOffer item={item} shops={shops} write={write} />}</td>
      <td>
        <button
          type="button"
          className="danger"
          disabled={write.isPending}
          onClick={() => {
            write.mutate(() =>
              apiRequest('delete', '/api/shopping/items/{item_id}', {
                params: { item_id: item.id },
              }),
            );
          }}
        >
          Remove
        </button>
      </td>
    </tr>
  );
}

function AddItem({ hardware, write }: { hardware: readonly PlatformOut[]; write: Write }) {
  const [name, setName] = useState('');
  return (
    <div className="shopping-add">
      <form
        aria-label="Add an item by name"
        onSubmit={(event) => {
          event.preventDefault();
          if (name.trim() !== '') {
            write.mutate(() =>
              apiRequest('post', '/api/shopping/items', { body: { name: name.trim() } }),
            );
            setName('');
          }
        }}
      >
        <input
          aria-label="New item name"
          placeholder="Item (e.g. HDMI adapter)"
          value={name}
          maxLength={200}
          onChange={(event) => {
            setName(event.target.value);
          }}
        />
        <button type="submit" disabled={write.isPending || name.trim() === ''}>
          Add item
        </button>
      </form>
      {hardware.length > 0 && (
        <select
          aria-label="Add wanted hardware"
          value=""
          disabled={write.isPending}
          onChange={(event) => {
            const platformId = event.target.value;
            if (platformId !== '') {
              write.mutate(() =>
                apiRequest('post', '/api/shopping/items', { body: { platform_id: platformId } }),
              );
            }
          }}
        >
          <option value="">Add wanted hardware…</option>
          {hardware.map((platform) => (
            <option key={platform.id} value={platform.id}>
              {platform.name}
            </option>
          ))}
        </select>
      )}
    </div>
  );
}

export function ShoppingPage() {
  const shopping = useShopping();
  const write = useShoppingWrite();
  const platforms = useQuery({
    queryKey: [...PLATFORMS_KEY],
    queryFn: ({ signal }) => apiRequest('get', '/api/platforms', { signal }),
  });
  const listed = onTheList(shopping.data);
  const hardware = wantedHardware(platforms.data ?? EMPTY_PLATFORMS).filter(
    (platform) => !listed.platforms.has(platform.id),
  );
  const shops = shopping.data?.shops ?? [];
  const anyUnlinked = (shopping.data?.items ?? []).some(
    (item) => item.want_line_id === null && item.platform_id === null,
  );
  const wanted = useQuery({
    queryKey: [WANTED_KEY, 'all'],
    queryFn: ({ signal }) => apiRequest('get', '/api/wanted', { signal }),
    enabled: anyUnlinked,
  });
  const lines = linkableLines(wanted.data ?? EMPTY_WANTED, listed.lines);
  return (
    <section className="page shopping-page">
      <p>
        <Link to="/wanted">← Wanted</Link>
      </p>
      <h1>Shopping list</h1>
      <p className="muted hint">
        Each shop has a budget; Remaining is the budget minus the offers marked Buy. One item can
        have several offers per shop. Add wanted games from the Wanted page.
      </p>
      {write.error && (
        <p role="alert" className="error">
          {write.error.message}{' '}
          <button
            type="button"
            onClick={() => {
              write.reset();
            }}
          >
            Dismiss
          </button>
        </p>
      )}
      {shopping.isPending && <p className="muted">Loading…</p>}
      {shopping.isError && (
        <p role="alert" className="error">
          Couldn't load the shopping list: {shopping.error.message}
        </p>
      )}
      {shopping.data && (
        <>
          <Shops shops={shops} write={write} />
          <section aria-labelledby="shopping-items">
            <h2 id="shopping-items">Items</h2>
            {shopping.data.items.length === 0 ? (
              <p className="muted">Nothing on the list yet.</p>
            ) : (
              <table className="shopping-table items">
                <thead>
                  <tr>
                    <th scope="col">Item</th>
                    {shops.map((shop) => (
                      <th key={shop.id} scope="col">
                        {shop.name}
                      </th>
                    ))}
                    <th scope="col">
                      <span className="visually-hidden">Add an offer</span>
                    </th>
                    <th scope="col">
                      <span className="visually-hidden">Remove</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {shopping.data.items.map((item) => (
                    <ItemRow key={item.id} item={item} shops={shops} lines={lines} write={write} />
                  ))}
                </tbody>
              </table>
            )}
            <AddItem hardware={hardware} write={write} />
          </section>
        </>
      )}
    </section>
  );
}
