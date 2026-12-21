import { useRef, useState, type FormEvent } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError, minorUnits, money, newRequestId, send, useAction, useData,
  type CartRow, type Order, type User, type Win } from './api';
import { Notice, Photo } from './ui';

export function Login({ signup, user, onUser }: { signup: boolean; user?: User; onUser: (user: User) => void }) {
  const [params] = useSearchParams();
  const next = params.get('next') || '/';
  const destination = /^\/(?:products\/\d+|cart|orders|wins|seller(?:\/new|\/\d+)?)?$/.test(next) ? next : '/';
  const navigate = useNavigate();
  const action = useAction();
  if (user) return <Navigate to={destination} replace />;
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget));
    void action.run(async () => {
      onUser(await send<User>(signup ? '/auth/signup' : '/auth/login', 'POST', form));
      navigate(destination, { replace: true });
    });
  }
  return <section className="narrow panel">
    <h1>{signup ? 'Create an account' : 'Sign in'}</h1>
    <form className="stack" onSubmit={submit}>
      {signup && <label>Name<input name="name" autoComplete="name" maxLength={80} required /></label>}
      <label>Email<input name="email" type="email" autoComplete="email" required /></label>
      <label>Password<input name="password" type="password" autoComplete={signup ? 'new-password' : 'current-password'}
        minLength={signup ? 10 : undefined} maxLength={128} required /></label>
      {signup && <small className="muted">Use at least 10 characters.</small>}
      <button className="button" disabled={action.busy}>{signup ? 'Create account' : 'Sign in'}</button>
      <Notice error>{action.error}</Notice>
    </form>
    <p>{signup ? 'Already have an account? ' : 'New to Lot & Loom? '}
      <Link to={(signup ? '/login' : '/signup') + '?next=' + encodeURIComponent(destination)}>{signup ? 'Sign in' : 'Create an account'}</Link>
    </p>
  </section>;
}

export function MockPayment({ total, heading, path, children, onPaid, onConflict }: {
  total: string; heading: string; path: string; children?: React.ReactNode;
  onPaid: (order: Order) => void; onConflict?: () => void;
}) {
  const [confirmed, setConfirmed] = useState(false);
  const request = useRef<{ total: string; path: string; id: string } | undefined>(undefined);
  const action = useAction();
  return <form className="panel stack" onSubmit={event => {
    event.preventDefault();
    if (!confirmed) return;
    if (request.current?.total !== total || request.current.path !== path) {
      request.current = { total, path, id: newRequestId() };
    }
    const requestId = request.current.id;
    void action.run(async () => {
      onPaid(await send<Order>(path, 'POST', { expected_total: total, request_id: requestId, confirmed: true }));
      request.current = undefined;
    }, failure => {
      if (failure instanceof ApiError && failure.status < 500) request.current = undefined;
      if (failure instanceof ApiError && failure.status === 409) onConflict?.();
    });
  }}>
    <h2>{heading}</h2>
    {children}
    <div className="total"><span>Total</span><strong>{money(total)}</strong></div>
    <label className="check"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} required />
      Confirm simulated payment</label>
    <button className="button" disabled={!confirmed || action.busy || Number(total) <= 0}>
      {action.busy ? 'Processing…' : 'Pay ' + money(total)}
    </button>
    <p className="muted small">Demo payment. No card details required.</p>
    <Notice error>{action.error}</Notice>
  </form>;
}

export function Cart() {
  const cart = useData<CartRow[]>('/cart/items');
  const [checkout, setCheckout] = useState(false);
  const [order, setOrder] = useState<Order>();
  const action = useAction();
  const total = ((cart.data || []).reduce((sum, item) =>
    sum + (item.unit_price ? minorUnits(item.unit_price) * item.quantity : 0), 0) / 100).toFixed(2);
  if (order) return <section className="empty"><h1>Payment successful</h1>
    <p>Order #{order.id} · {money(order.total)}</p><Link className="button" to="/orders">View orders</Link></section>;
  return <section>
    <div className="section-title"><h1>Cart</h1><Link to="/">Continue shopping</Link></div>
    <Notice error>{cart.error || action.error}</Notice>
    {cart.loading && <Notice>Loading your cart…</Notice>}
    {cart.data?.length === 0 && <div className="empty"><h2>Your cart is empty</h2><Link className="button" to="/">Browse listings</Link></div>}
    {Boolean(cart.data?.length) && <div className="cart-layout">
      <div className="panel">
        {cart.data?.map(item => <article className="cart-item" key={item.product_id}>
          <Photo src={item.image} alt="" />
          <div><Link to={'/products/' + item.product_id}>{item.title}</Link>
            <p className="muted">{money(item.unit_price)} each</p>
            {(item.stock < item.quantity || item.status !== 'active' || !item.unit_price) && <p className="error-text">Unavailable at this quantity</p>}
          </div>
          <div className="quantity-actions">
            {item.listing_type === 'fixed' && <label>Quantity<select disabled={action.busy}
              value={item.quantity} onChange={event => {
                const quantity = Number(event.target.value);
                void action.run(async () => cart.setData(await send<CartRow[]>('/cart/items/' + item.product_id, 'PATCH', { quantity })));
              }}>
              {[...new Set([item.quantity, ...Array.from({ length: Math.min(99, item.stock) }, (_, index) => index + 1)])]
                .sort((a, b) => a - b).map(value => <option key={value}>{value}</option>)}
            </select></label>}
            <button className="text-button" disabled={action.busy} onClick={() => void action.run(async () => {
              await send('/cart/items/' + item.product_id, 'DELETE');
              cart.refresh();
            })}>Remove</button>
          </div>
        </article>)}
      </div>
      {checkout
        ? <MockPayment total={total} heading="Mock checkout" path="/checkout" onPaid={setOrder}
          onConflict={() => { void send<CartRow[]>('/cart/items', 'GET').then(cart.setData).catch(() => undefined); }} />
        : <section className="panel stack"><h2>Order summary</h2>
          <div className="total"><span>Subtotal</span><strong>{money(total)}</strong></div>
          <button className="button" onClick={() => setCheckout(true)}>Proceed to checkout</button>
        </section>}
    </div>}
  </section>;
}

export function Orders() {
  const orders = useData<Order[]>('/orders');
  return <section><h1>Order history</h1><Notice error>{orders.error}</Notice>
    {orders.loading && <Notice>Loading orders…</Notice>}
    {orders.data?.length === 0 && <div className="empty"><h2>No orders yet</h2><Link to="/">Browse listings</Link></div>}
    <div className="stack">{orders.data?.map(order =>
      <article className="panel order" key={order.id}>
        <header><div><h2>Order #{order.id}</h2><span className="muted">{new Date(order.created_at).toLocaleString()}</span></div>
          <span className="pill live">Mock payment complete</span></header>
        <ul>{order.items.map(item => <li key={item.product_id}>
          <Link to={'/products/' + item.product_id}>{item.title}</Link><span>{item.quantity} × {money(item.unit_price)}</span>
        </li>)}</ul>
        <div className="total"><span>Total</span><strong>{money(order.total)}</strong></div>
      </article>,
    )}</div>
  </section>;
}

export function Wins() {
  const wins = useData<Win[]>('/wins');
  const [pay, setPay] = useState<number>();
  const [feedback, setFeedback] = useState('');
  return <section><h1>My wins</h1><Notice error>{wins.error}</Notice><Notice>{feedback}</Notice>
    {wins.loading && <Notice>Loading wins…</Notice>}
    {wins.data?.length === 0 && <div className="empty"><h2>No auction wins yet</h2><Link to="/?listing_type=auction&sort=ending_soon">Browse auctions</Link></div>}
    <div className="stack">{wins.data?.map(win =>
      <article className="panel order" key={win.product_id}>
        <div className="cart-item"><Photo src={win.image} alt="" /><div>
          <h2><Link to={'/products/' + win.product_id}>{win.title}</Link></h2><p>Winning bid · {money(win.amount)}</p></div>
          {win.order_id ? <Link to="/orders">Paid · Order #{win.order_id}</Link> :
            <button className="button" onClick={() => setPay(pay === win.product_id ? undefined : win.product_id)}>
              {pay === win.product_id ? 'Cancel' : 'Pay Now'}</button>}
        </div>
        {pay === win.product_id && <MockPayment total={win.amount} heading="Pay for auction win"
          path={'/wins/' + win.product_id + '/pay'} onPaid={order => {
          setPay(undefined); setFeedback('Mock payment completed for order #' + order.id + '.'); wins.refresh();
        }} />}
      </article>,
    )}</div>
  </section>;
}
