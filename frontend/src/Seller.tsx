import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { send, types, useAction, useData, type Category, type Draft, type ListingType, type Product } from './api';
import { Catalogue } from './Catalogue';
import { Notice } from './ui';

export function SellerHome({ categories }: { categories: Category[] }) {
  return <><div className="section-title"><h1>Seller studio</h1><Link className="button" to="/seller/new">New listing</Link></div>
    <Catalogue hero={false} categories={categories} /></>;
}

export function SellerRoute({ categories }: { categories: Category[] }) {
  const { id } = useParams();
  const listing = useData<Product>(id ? '/admin/products/' + id : null);
  if (id && !listing.data) return <Notice error={Boolean(listing.error)}>{listing.error || 'Loading listing…'}</Notice>;
  return <ListingEditor key={id || 'new'} categories={categories} product={listing.data} />;
}

function asLocal(timestamp: string | null | undefined) {
  if (!timestamp) return '';
  const date = new Date(timestamp);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function parseSpecs(specs: string) {
  return Object.fromEntries(specs.split('\n').filter(line => line.trim()).map(line => {
    const separator = line.indexOf(':');
    if (separator < 1 || !line.slice(separator + 1).trim()) throw new Error('Use one “Name: Value” specification per line.');
    return [line.slice(0, separator).trim(), line.slice(separator + 1).trim()];
  }));
}

export function ListingEditor({ categories, product }: { categories: Category[]; product?: Product }) {
  const [title, setTitle] = useState(product?.title || '');
  const [description, setDescription] = useState(product?.description || '');
  const [category, setCategory] = useState(product?.category || '');
  const [tags, setTags] = useState(product?.tags.join(', ') || '');
  const [specs, setSpecs] = useState(Object.entries(product?.specs || {}).map(([key, value]) => key + ': ' + value).join('\n'));
  const [notes, setNotes] = useState('');
  const [draftFeedback, setDraftFeedback] = useState('');
  const [listingType, setListingType] = useState<ListingType>(product?.listing_type || 'fixed');
  const locked = Boolean(product && (product.bid_count || product.status !== 'active' ||
    (product.ends_at && Date.parse(product.ends_at) <= Date.parse(product.server_time))));
  const navigate = useNavigate();
  const draft = useAction();
  const save = useAction();

  function generate() {
    setDraftFeedback('');
    void draft.run(async () => {
      const { draft: fields } = await send<{ draft: Draft }>('/admin/ai/listing-draft', 'POST', { notes });
      setTitle(fields.title); setDescription(fields.description); setCategory(fields.category);
      setTags(fields.tags.join(', '));
      setSpecs(Object.entries(fields.specs).map(([key, value]) => key + ': ' + value).join('\n'));
      setDraftFeedback('Draft added to the form. Review it before saving.');
    });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) || '').trim();
    function timestamp(name: 'starts_at' | 'ends_at') {
      const raw = text(name);
      if (raw === asLocal(product?.[name])) return product?.[name] || null;
      return raw ? new Date(raw).toISOString() : null;
    }
    void save.run(async () => {
      const fixed = listingType === 'fixed';
      const terms = locked && product ? {
        price: product.price, buy_now_price: product.buy_now_price, starting_price: product.starting_price,
        reserve_price: product.reserve_price || null, minimum_increment: product.minimum_increment,
        starts_at: product.starts_at, ends_at: product.ends_at, stock: fixed ? product.stock : 1,
      } : {
        price: fixed ? text('price') : null,
        buy_now_price: listingType === 'auction_buy_now' ? text('buy_now_price') : null,
        starting_price: fixed ? null : text('starting_price'),
        reserve_price: fixed ? null : text('reserve_price') || null,
        minimum_increment: fixed ? null : text('minimum_increment'),
        starts_at: fixed ? null : timestamp('starts_at'), ends_at: fixed ? null : timestamp('ends_at'),
        stock: fixed ? Number(text('stock')) : 1,
      };
      const body = {
        title, description, category, listing_type: listingType, ...terms,
        tags: tags.split(',').map(tag => tag.trim()).filter(Boolean), specs: parseSpecs(specs),
        images: text('images').split('\n').map(line => line.trim()).filter(Boolean),
      };
      const saved = await send<Product>(product ? '/admin/products/' + product.id : '/admin/products',
        product ? 'PUT' : 'POST', body);
      navigate('/products/' + saved.id);
    });
  }

  return <section className="seller-editor">
    <div className="section-title"><h1>{product ? 'Edit listing' : 'Create listing'}</h1><Link to="/seller">Seller studio</Link></div>
    <div className="editor-grid">
      <form onSubmit={submit} className="panel stack">
        <h2>Listing details</h2>
        <label>Title<input required maxLength={120} value={title} onChange={event => setTitle(event.target.value)} /></label>
        <label>Description<textarea required rows={4} maxLength={4000} value={description} onChange={event => setDescription(event.target.value)} /></label>
        <label>Category<select required value={category} onChange={event => setCategory(event.target.value)}>
          <option value="">Select a category</option>{categories.map(item => <option key={item.slug} value={item.slug}>{item.name}</option>)}
        </select></label>
        <label>Tags<input placeholder="Separate tags with commas" value={tags} onChange={event => setTags(event.target.value)} /></label>
        <label>Specifications<textarea rows={3} placeholder="Material: Solid oak" value={specs} onChange={event => setSpecs(event.target.value)} /></label>
        <label>Product image paths<textarea rows={2} name="images" placeholder="/products/12-0.webp" defaultValue={product?.images.join('\n')} />
          <small className="muted">Add one local image path per line.</small></label>
        <fieldset disabled={locked}>
          <legend>Pricing and availability</legend>
          {locked && <p className="notice">Auction terms are locked. You can still update the listing details.</p>}
          <label>Listing type<select value={listingType} onChange={event => setListingType(event.target.value as ListingType)}>
            {Object.entries(types).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></label>
          {listingType === 'fixed'
            ? <div className="form-grid">
              <label>Price (₹)<input required name="price" type="number" min="0.01" step="0.01" defaultValue={product?.price || ''} /></label>
              <label>Stock<input required name="stock" type="number" min="0" max="10000" defaultValue={product?.stock ?? 1} /></label>
            </div>
            : <div className="form-grid">
              <label>Start time<input required name="starts_at" type="datetime-local" defaultValue={asLocal(product?.starts_at)} /></label>
              <label>End time<input required name="ends_at" type="datetime-local" defaultValue={asLocal(product?.ends_at)} /></label>
              <label>Starting price (₹)<input required name="starting_price" type="number" min="0.01" step="0.01" defaultValue={product?.starting_price || ''} /></label>
              <label>Reserve price (₹)<input name="reserve_price" type="number" min="0.01" step="0.01" defaultValue={product?.reserve_price || ''} /></label>
              <label>Minimum bid increment (₹)<input required name="minimum_increment" type="number" min="0.01" step="0.01" defaultValue={product?.minimum_increment || ''} /></label>
              {listingType === 'auction_buy_now' && <label>Buy Now price (₹)<input required name="buy_now_price" type="number" min="0.01" step="0.01" defaultValue={product?.buy_now_price || ''} /></label>}
            </div>}
        </fieldset>
        <Notice error>{save.error}</Notice>
        <button className="button" disabled={save.busy}>{save.busy ? 'Saving…' : 'Save listing'}</button>
      </form>
      <aside className="panel stack assistant">
        <h2><span aria-hidden="true">✦ </span>Listing assistant</h2>
        <p>Turn a few product notes into a draft you can edit.</p>
        <label>Product notes<textarea rows={6} value={notes} maxLength={2500} onChange={event => setNotes(event.target.value)}
          placeholder={'Solid oak side table\n45 × 45 cm\nLight marks on the top'} /></label>
        <button className="button button-soft" disabled={draft.busy || notes.trim().length < 5}
          onClick={generate}>{draft.busy ? 'Drafting…' : 'Generate draft'}</button>
        <Notice error>{draft.error}</Notice><Notice>{draftFeedback}</Notice>
      </aside>
    </div>
  </section>;
}
