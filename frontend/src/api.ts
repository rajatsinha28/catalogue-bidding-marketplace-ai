import { useCallback, useEffect, useRef, useState } from 'react';

export type ListingType = 'fixed' | 'auction' | 'auction_buy_now';
export type Product = {
  id: number; title: string; description: string; category: string; tags: string[];
  specs: Record<string, string>; images: string[]; listing_type: ListingType;
  status: 'active' | 'sold' | 'no_sale' | 'purchased'; display_price: string;
  price: string | null; buy_now_price: string | null; starting_price: string | null;
  current_bid: string | null; minimum_increment: string | null; reserve_price?: string | null;
  starts_at: string | null; ends_at: string | null; stock: number; bid_count: number;
  version: number; created_at: string; server_time: string; score?: number;
};
export type Category = { slug: string; name: string };
export type User = { id: number; name: string; email: string; role: 'buyer' | 'admin' };
export type Page = { items: Product[]; total: number };
export type Draft = Pick<Product, 'title' | 'description' | 'category' | 'tags' | 'specs'>;
export type CartRow = {
  product_id: number; title: string; image?: string; quantity: number; unit_price: string | null;
  listing_type: ListingType; stock: number; status: Product['status']; ends_at: string | null;
};
export type Order = {
  id: number; total: string; created_at: string; kind: 'cart' | 'win';
  items: { product_id: number; title: string; quantity: number; unit_price: string }[];
};
export type Win = {
  product_id: number; title: string; image?: string; amount: string; order_id: number | null; closed_at: string;
};
export type Bid = { id: number; bidder: string; amount: string; created_at: string };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch('/api' + path, {
    ...options,
    credentials: 'same-origin',
    headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
  });
  if (response.status === 204) return undefined as T;
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = payload?.detail;
    const message = Array.isArray(detail)
      ? detail.map(item => item.msg).join(' ')
      : typeof detail === 'string' ? detail : 'The request failed. Please try again.';
    throw new ApiError(response.status, message);
  }
  return payload as T;
}

export function send<T>(path: string, method: string, body?: unknown) {
  return api<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });
}

export function message(error: unknown) {
  return error instanceof Error ? error.message : 'Something went wrong. Please try again.';
}

export function useData<T>(path: string | null) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(Boolean(path));
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision(value => value + 1), []);
  useEffect(() => {
    const controller = new AbortController();
    setError('');
    setData(undefined);
    if (!path) { setLoading(false); return; }
    setLoading(true);
    api<T>(path, { signal: controller.signal })
      .then(value => { if (!controller.signal.aborted) setData(value); })
      .catch(failure => { if (!controller.signal.aborted) setError(message(failure)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [path, revision]);
  return { data, error, loading, refresh, setData };
}

export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const lock = useRef(false);
  const run = async (action: () => Promise<void>, onError?: (error: unknown) => void) => {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError('');
    try { await action(); } catch (failure) {
      setError(message(failure));
      onError?.(failure);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  };
  return { busy, error, run };
}

export const types: Record<ListingType, string> = {
  fixed: 'Fixed price', auction: 'Auction', auction_buy_now: 'Auction + Buy Now',
};
export const money = (value: string | number | null) => value == null ? '—' :
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2,
    minimumFractionDigits: 0 }).format(Number(value));

export function addMoney(value: string, increment: string) {
  return ((minorUnits(value) + minorUnits(increment)) / 100).toFixed(2);
}

export function minorUnits(value: string) {
  const [whole, fraction = ''] = value.split('.');
  return Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
}

export function newRequestId() {
  // getRandomValues also works when Docker is opened over a non-secure local hostname.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}
