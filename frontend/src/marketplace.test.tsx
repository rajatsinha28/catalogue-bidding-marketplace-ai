import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Catalogue } from './Catalogue';
import { Guard } from './main';
import { ListingEditor } from './Seller';
import { remainingLabel } from './Product';

const categories = [{ slug: 'furniture', name: 'Furniture' }];

function json(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), { status });
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('catalogue', () => {
  it('uses URL-backed search, category filter and sort controls', async () => {
    const request = vi.fn(async () => json({ items: [], total: 0 }));
    vi.stubGlobal('fetch', request);
    render(<MemoryRouter><Catalogue categories={categories} /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText('Category'), { target: { value: 'furniture' } });
    fireEvent.change(screen.getByLabelText('Sort by'), { target: { value: 'ending_soon' } });
    fireEvent.change(screen.getByLabelText('Search products'), { target: { value: 'oak' } });
    fireEvent.click(screen.getByRole('button', { name: /^Search$/ }));
    await waitFor(() => expect(request).toHaveBeenCalledWith(
      '/api/products?category=furniture&sort=ending_soon&q=oak', expect.anything(),
    ));
  });

  it('shows the fallback notice and preserved filters when AI is unavailable', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => json({
      items: [], total: 0, fallback: url.endsWith('/ai/search'), filters: { brand: 'Apple', max_price: '20000' },
    })));
    render(<MemoryRouter><Catalogue categories={categories} /></MemoryRouter>);
    fireEvent.click(screen.getByRole('button', { name: 'AI search' }));
    fireEvent.change(screen.getByLabelText('Search products'), { target: { value: 'oak' } });
    fireEvent.click(screen.getByRole('button', { name: /^Search$/ }));
    expect(await screen.findByText(/Showing keyword matches.*Apple.*Up to.*20,000/)).toBeTruthy();
  });
});

it('keeps AI-generated seller fields editable', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => json({
    draft: { title: 'Oak table', description: 'Solid oak table', category: 'furniture', tags: ['oak'],
      specs: { Material: 'Oak' } },
  })));
  render(<MemoryRouter><ListingEditor categories={categories} /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText('Product notes'), { target: { value: 'Solid oak table' } });
  fireEvent.click(screen.getByRole('button', { name: 'Generate draft' }));
  const title = screen.getByLabelText('Title') as HTMLInputElement;
  await waitFor(() => expect(title.value).toBe('Oak table'));
  fireEvent.change(title, { target: { value: 'Edited oak table' } });
  expect(title.value).toBe('Edited oak table');
});

it('redirects an unauthenticated buyer route to sign-in', async () => {
  render(<MemoryRouter initialEntries={['/cart']}><Routes>
    <Route path="/cart" element={<Guard loading={false} role="buyer"><p>Private cart</p></Guard>} />
    <Route path="/login" element={<h1>Sign in first</h1>} />
  </Routes></MemoryRouter>);
  expect(await screen.findByRole('heading', { name: 'Sign in first' })).toBeTruthy();
});

it('formats auction countdowns without going negative', () => {
  expect(remainingLabel(120_000)).toBe('00:02:00');
  expect(remainingLabel(119_000)).toBe('00:01:59');
  expect(remainingLabel(-120)).toBe('00:00:00');
});
