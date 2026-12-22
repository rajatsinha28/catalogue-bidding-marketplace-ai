import { useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { money, send, types, useAction, useData, type Category, type Page } from './api';
import { Notice, ProductCard } from './ui';

type AiResults = Page & {
  fallback: boolean; fallback_reason: string | null;
  filters: { keywords: string; category: string | null; brand: string | null; max_price: string | null; min_price: string | null };
};

export function Catalogue({ categories, hero = true }: { categories: Category[]; hero?: boolean }) {
  const [params, setParams] = useSearchParams();
  const query = params.get('q') || '';
  const [term, setTerm] = useState(query);
  const [smart, setSmart] = useState(false);
  const [ai, setAi] = useState<AiResults>();
  const operation = useAction();
  const list = useData<Page>(ai ? null : '/products?' + params.toString());
  const page = Math.max(1, Number(params.get('page')) || 1);
  const results = ai || list.data;

  function filter(key: string, value: string) {
    setAi(undefined);
    const next = new URLSearchParams(params);
    value ? next.set(key, value) : next.delete(key);
    if (key !== 'page') next.delete('page');
    setParams(next);
  }

  function search(event: FormEvent) {
    event.preventDefault();
    if (!smart || !term.trim()) { filter('q', term.trim()); return; }
    void operation.run(async () => setAi(await send<AiResults>('/ai/search', 'POST', { query: term.trim() })));
  }

  return <>
    {hero && <section className="hero">
      <div className="hero-copy">
        <h1>Shop &amp; bid.</h1>
        <p>Shop fixed-price finds or place a bid in a live auction.</p>
        <a className="button hero-button" href="#catalogue">Explore the catalogue</a>
      </div>
      <div className="hero-image" aria-hidden="true">
        <div className="hero-disc" />
        <img src="/products/12-1.webp" alt="" fetchPriority="high" />
      </div>
    </section>}
    <section id="catalogue" className="catalogue">
      <div className="section-title"><h2>{hero ? 'Explore the catalogue' : 'Manage listings'}</h2>
        {results && <span className="muted">{results.total} {results.total === 1 ? 'listing' : 'listings'}</span>}
      </div>
      <form className="search-row" onSubmit={search}>
        <label className="sr-only" htmlFor="search">Search products</label>
        <input id="search" value={term} maxLength={smart ? 300 : 200}
          placeholder={smart ? 'Try “wooden furniture under ₹50,000”' : 'Search for products…'}
          onChange={event => setTerm(event.target.value)} />
        <button type="button" className={smart ? 'button button-soft smart active' : 'button button-soft smart'}
          aria-pressed={smart} onClick={() => { setSmart(!smart); if (ai) setAi(undefined); }}>
          <span aria-hidden="true">✦</span> AI search
        </button>
        <button className="button" disabled={operation.busy}>{operation.busy ? 'Searching…' : 'Search'}</button>
      </form>
      <Notice error>{operation.error || list.error}</Notice>
      {ai && <div className="ai-result">
        <Notice>{[
          ai.fallback
            ? 'AI search is temporarily unavailable. Showing keyword matches.'
            : 'AI matches',
          !ai.fallback && ai.filters.keywords,
          categories.find(category => category.slug === ai.filters.category)?.name,
          ai.filters.brand,
          ai.filters.min_price && 'From ' + money(ai.filters.min_price),
          ai.filters.max_price && 'Up to ' + money(ai.filters.max_price),
        ].filter(Boolean).join(' · ')}</Notice>
        <button className="button button-soft" onClick={() => setAi(undefined)}>Back to catalogue</button>
      </div>}
      {!ai && <div className="filters">
        <label>Category<select value={params.get('category') || ''} onChange={event => filter('category', event.target.value)}>
          <option value="">All categories</option>
          {categories.map(category => <option key={category.slug} value={category.slug}>{category.name}</option>)}
        </select></label>
        <label>Listing type<select value={params.get('listing_type') || ''} onChange={event => filter('listing_type', event.target.value)}>
          <option value="">All listings</option>
          {Object.entries(types).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select></label>
        <label className="sort">Sort by<select value={params.get('sort') || 'newest'} onChange={event => filter('sort', event.target.value)}>
          <option value="newest">Newest</option><option value="price_asc">Price: low to high</option>
          <option value="price_desc">Price: high to low</option><option value="ending_soon">Ending soon</option>
        </select></label>
      </div>}
      {!ai && list.loading && <Notice>Loading listings…</Notice>}
      {results?.items.length === 0 && <div className="empty"><h3>No matching listings</h3><p>Try a different search or change your filters.</p>
        <button className="button button-soft" onClick={() => { setAi(undefined); setTerm(''); setParams({}); }}>Clear search and filters</button></div>}
      <div className="product-grid">{results?.items.map(product =>
        <ProductCard key={product.id} product={product} category={categories.find(item => item.slug === product.category)?.name} />,
      )}</div>
      {!ai && results && results.total > 12 && <nav className="pagination" aria-label="Results pages">
        <button className="button button-soft" disabled={page <= 1} onClick={() => filter('page', String(page - 1))}>Previous</button>
        <span>Page {page} of {Math.ceil(results.total / 12)}</span>
        <button className="button button-soft" disabled={page * 12 >= results.total} onClick={() => filter('page', String(page + 1))}>Next</button>
      </nav>}
    </section>
  </>;
}
