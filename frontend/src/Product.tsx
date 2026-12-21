import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import { addMoney, ApiError, money, newRequestId, send, types, useAction, useData,
  type Bid, type Category, type Product, type User } from './api';
import { Notice, Photo, priceLabel, statusLabel } from './ui';

export function remainingLabel(ms: number) {
  const seconds = Math.max(0, Math.ceil(ms / 1000));
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = seconds % 60;
  return days ? [days + 'd', hours + 'h', minutes + 'm'].join(' ') :
    [hours, minutes, rest].map(value => String(value).padStart(2, '0')).join(':');
}

function useLiveProduct(id: string, update: (product: Product) => void) {
  const [connected, setConnected] = useState(false);
  const current = useRef(update);
  current.current = update;
  useEffect(() => {
    let stop = false;
    let socket: WebSocket;
    let retry: number | undefined;
    let delay = 400;
    function connect() {
      const scheme = location.protocol === 'https:' ? 'wss://' : 'ws://';
      socket = new WebSocket(scheme + location.host + '/ws/products/' + id);
      socket.onopen = () => { if (!stop) { delay = 400; setConnected(true); } };
      socket.onmessage = event => {
        if (stop) return;
        const payload = JSON.parse(event.data);
        if (payload.schema_version === 1 && String(payload.product_id) === id) current.current(payload.product);
      };
      socket.onclose = event => {
        if (stop) return;
        setConnected(false);
        if (event.code !== 1008) {
          retry = window.setTimeout(connect, delay);
          delay = Math.min(5000, delay * 2);
        }
      };
    }
    if (/^\d+$/.test(id)) connect();
    return () => { stop = true; window.clearTimeout(retry); socket?.close(); };
  }, [id]);
  return connected;
}

export function ProductRoute({ user, categories }: { user?: User; categories: Category[] }) {
  const { id = '' } = useParams();
  return <ProductView key={id} id={id} user={user} categories={categories} />;
}

function ProductView({ id, user, categories }: { id: string; user?: User; categories: Category[] }) {
  const detail = useData<Product>('/products/' + id);
  const bidsPath = detail.data?.listing_type === 'fixed' ? null : '/products/' + id + '/bids';
  const history = useData<Bid[]>(bidsPath);
  const [live, setLive] = useState<Product>();
  const [selected, setSelected] = useState(0);
  const [amount, setAmount] = useState('');
  const [quantity, setQuantity] = useState(1);
  const [feedback, setFeedback] = useState('');
  const [time, setTime] = useState(Date.now);
  const [offset, setOffset] = useState(0);
  const [older, setOlder] = useState<Bid[]>([]);
  const [olderDone, setOlderDone] = useState(false);
  const bidRequest = useRef<{ amount: string; id: string } | undefined>(undefined);
  const action = useAction();
  const loadOlder = useAction();
  const connected = useLiveProduct(id, value => {
    setOffset(Date.parse(value.server_time) - Date.now());
    setLive(previous => previous && previous.version > value.version ? previous : value);
  });
  const product = live && (!detail.data || live.version >= detail.data.version) ? live : detail.data;
  const count = product?.bid_count;
  const refreshBids = history.refresh;
  useEffect(() => { if (count !== undefined && bidsPath) refreshBids(); }, [count, bidsPath, refreshBids]);
  useEffect(() => {
    if (detail.data) setOffset(Date.parse(detail.data.server_time) - Date.now());
  }, [detail.data]);
  useEffect(() => {
    const timer = window.setInterval(() => setTime(Date.now()), 250);
    return () => window.clearInterval(timer);
  }, []);

  if (!product) return <Notice error={Boolean(detail.error)}>{detail.error || 'Loading listing…'}</Notice>;
  const now = time + offset;
  const status = statusLabel(product, now);
  const activeAuction = status === 'Live auction';
  const fixed = product.listing_type === 'fixed';
  const canBuy = product.stock > 0 && (fixed || (activeAuction && product.buy_now_price
    && Number(product.current_bid) < Number(product.buy_now_price)));
  const minimum = product.current_bid
    ? addMoney(product.current_bid, product.minimum_increment || '0')
    : product.starting_price || '0';
  const currentHistory = history.data || [];
  const mergedHistory = [...new Map([...currentHistory, ...older].map(bid => [bid.id, bid])).values()];

  function submitBid(event: FormEvent) {
    event.preventDefault();
    setFeedback('');
    if (!bidRequest.current || bidRequest.current.amount !== amount) {
      bidRequest.current = { amount, id: newRequestId() };
    }
    const requestId = bidRequest.current.id;
    void action.run(async () => {
      const result = await send<{ product: Product }>('/products/' + id + '/bids', 'POST',
        { amount, request_id: requestId });
      setLive(previous => previous && previous.version > result.product.version ? previous : result.product);
      bidRequest.current = undefined;
      setAmount('');
      setFeedback('Your bid was accepted.');
    }, failure => {
      if (failure instanceof ApiError && failure.status < 500) bidRequest.current = undefined;
    });
  }

  return <article className="product-page">
    <Link className="back-link" to="/">Catalogue</Link>
    <div className="product-layout">
      <section aria-label="Product photos">
        <Photo className="detail-photo" src={product.images[selected] || product.images[0]} alt={product.title} />
        {product.images.length > 1 && <div className="thumbnails">{product.images.map((src, index) =>
          <button key={src} aria-label={'Show photo ' + (index + 1)} aria-pressed={selected === index}
            onClick={() => setSelected(index)}><Photo src={src} alt="" /></button>)}</div>}
      </section>
      <section className="product-info">
        <div className="badges"><span className="pill">{types[product.listing_type]}</span>
          <span className={'pill ' + (activeAuction ? 'live' : '')}>{status}</span></div>
        <p className="muted">{categories.find(category => category.slug === product.category)?.name}</p>
        <h1>{product.title}</h1>
        <p>{product.description}</p>
        <div className="purchase-panel">
          <div className="bid-readout"><div><span className="muted">{priceLabel(product)}</span>
            <strong data-testid="current-price">{money(product.display_price)}</strong></div>
            {activeAuction && product.ends_at && <div className="countdown">
              <span className="muted">Ends in</span><strong aria-label="Time remaining">{remainingLabel(Date.parse(product.ends_at) - now)}</strong>
            </div>}
            {status === 'Scheduled' && product.starts_at && <div className="countdown">
              <span className="muted">Starts in</span><strong>{remainingLabel(Date.parse(product.starts_at) - now)}</strong>
            </div>}
          </div>
          {!fixed && <p className="muted small">{connected ? 'Live updates connected' : 'Connecting to live updates…'} · {product.bid_count} bids</p>}
          {activeAuction && user?.role === 'buyer' && <form className="bid-form" onSubmit={submitBid}>
            <label>Bid amount (₹)<input inputMode="decimal" type="number" step="0.01" min="0.01" required
              placeholder={minimum} value={amount} onChange={event => setAmount(event.target.value)} /></label>
            <button className="button" disabled={action.busy}>Place bid</button>
            <p className="muted small">Minimum bid {money(minimum)}. Bids in the final two minutes extend the auction.</p>
          </form>}
          {canBuy && user?.role === 'buyer' && <div className="purchase-controls">
            {fixed && <label>Quantity<input type="number" min={1} max={Math.min(99, product.stock)} value={quantity}
              onChange={event => setQuantity(Number(event.target.value))} /></label>}
            <button className={'button ' + (fixed ? '' : 'button-soft')} disabled={action.busy || quantity < 1 ||
              (fixed && quantity > product.stock)} onClick={() => {
              setFeedback('');
              void action.run(async () => {
                await send('/cart/items', 'POST', { product_id: product.id, quantity: fixed ? quantity : 1 });
                setFeedback('Added to your cart.');
              });
            }}>{fixed ? 'Add to cart' : 'Buy Now · ' + money(product.buy_now_price)}</button>
            {fixed && <span className="muted small">{product.stock} available</span>}
          </div>}
          {!user && (canBuy || activeAuction) && <Link className="button" to={'/login?next=/products/' + id}>Sign in to {activeAuction ? 'bid' : 'buy'}</Link>}
          {user?.role === 'admin' && <Link className="button button-soft" to={'/seller/' + id}>Edit listing</Link>}
          <Notice error>{action.error}</Notice>
          {feedback && <Notice>{feedback} {feedback.includes('cart') && <Link to="/cart">View cart</Link>}</Notice>}
        </div>
      </section>
    </div>
    <div className="product-lower">
      <section className="panel"><h2>Specifications</h2>
        {Object.keys(product.specs).length ? <dl className="specs">{Object.entries(product.specs).map(([key, value]) =>
          <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl> : <p className="muted">No specifications provided.</p>}
        {product.tags.length > 0 && <div className="badges">{product.tags.map((tag, index) => <span key={index} className="pill">{tag}</span>)}</div>}
      </section>
      {!fixed && <section className="panel"><h2>Bid history</h2>
        <Notice error>{history.error || loadOlder.error}</Notice>
        {mergedHistory.length ? <ul className="bids">{mergedHistory.map(bid =>
          <li key={bid.id}><span>{bid.bidder}<small>{new Date(bid.created_at).toLocaleString()}</small></span><strong>{money(bid.amount)}</strong></li>)}
        </ul> : <p className="muted">{history.loading ? 'Loading bids…' : 'No bids yet.'}</p>}
        {!olderDone && mergedHistory.length >= 50 && <button className="button button-soft" disabled={loadOlder.busy}
          onClick={() => void loadOlder.run(async () => {
            const result = await send<Bid[]>(bidsPath + '?before=' + mergedHistory.at(-1)?.id, 'GET');
            setOlder(previous => [...previous, ...result]);
            setOlderDone(result.length < 50);
          })}>Load older bids</button>}
      </section>}
    </div>
  </article>;
}
