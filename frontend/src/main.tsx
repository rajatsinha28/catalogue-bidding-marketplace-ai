import { useEffect, useState, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { ApiError, api, message, send, useData, type Category, type User } from './api';
import { Login, Cart, Orders, Wins } from './Account';
import { Catalogue } from './Catalogue';
import { ProductRoute } from './Product';
import { SellerHome, SellerRoute } from './Seller';
import { Notice } from './ui';
import './style.css';

export function Guard({ user, role, loading, children }: {
  user?: User; role: User['role']; loading: boolean; children: ReactNode;
}) {
  const location = useLocation();
  if (loading) return <Notice>Checking your session…</Notice>;
  if (!user) return <Navigate replace to={'/login?next=' + encodeURIComponent(location.pathname)} />;
  if (user.role !== role) return <Notice error>This page requires a {role === 'admin' ? 'seller' : 'buyer'} account.</Notice>;
  return children;
}

function App() {
  const [user, setUser] = useState<User>();
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState('');
  const location = useLocation();
  const categories = useData<Category[]>('/categories');
  const categoryData = categories.data || [];
  useEffect(() => {
    const controller = new AbortController();
    api<User>('/auth/me', { signal: controller.signal })
      .then(setUser)
      .catch(failure => {
        if (!controller.signal.aborted && (!(failure instanceof ApiError) || failure.status !== 401))
          setError(message(failure));
      })
      .finally(() => { if (!controller.signal.aborted) setChecking(false); });
    return () => controller.abort();
  }, []);
  useEffect(() => { window.scrollTo(0, 0); }, [location.pathname]);

  async function signOut() {
    try {
      await send('/auth/logout', 'POST');
      setUser(undefined);
      setError('');
    } catch (failure) {
      setError(message(failure));
    }
  }

  return <>
    <a className="skip-link" href="#main">Skip to content</a>
    <header className="site-header">
      <div className="shell nav">
        <Link to="/" className="wordmark">Lot<span>&amp;</span>Loom</Link>
        <nav aria-label="Main navigation">
          <NavLink to="/" end>Catalogue</NavLink>
          {user?.role === 'buyer' && <><NavLink to="/wins">My wins</NavLink><NavLink to="/orders">Orders</NavLink><NavLink to="/cart">Cart</NavLink></>}
          {user?.role === 'admin' && <NavLink to="/seller">Seller studio</NavLink>}
        </nav>
        <div className="account">
          {user ? <><span className="account-name" title={user.name}>{user.name}</span>
            <button className="button button-soft" onClick={() => void signOut()}>Sign out</button></>
            : !checking && <Link className="button button-soft" to="/login">Sign in</Link>}
        </div>
      </div>
    </header>
    <main className="shell main" id="main">
      <Notice error>{error || categories.error}</Notice>
      <Routes>
        <Route path="/" element={<Catalogue categories={categoryData} />} />
        <Route path="/products/:id" element={<ProductRoute user={user} categories={categoryData} />} />
        <Route path="/login" element={<Login key="login" signup={false} user={user} onUser={setUser} />} />
        <Route path="/signup" element={<Login key="signup" signup user={user} onUser={setUser} />} />
        <Route path="/cart" element={<Guard role="buyer" user={user} loading={checking}><Cart /></Guard>} />
        <Route path="/orders" element={<Guard role="buyer" user={user} loading={checking}><Orders /></Guard>} />
        <Route path="/wins" element={<Guard role="buyer" user={user} loading={checking}><Wins /></Guard>} />
        <Route path="/seller" element={<Guard role="admin" user={user} loading={checking}>
          <SellerHome categories={categoryData} /></Guard>} />
        <Route path="/seller/new" element={<Guard role="admin" user={user} loading={checking}>
          <SellerRoute categories={categoryData} /></Guard>} />
        <Route path="/seller/:id" element={<Guard role="admin" user={user} loading={checking}>
          <SellerRoute categories={categoryData} /></Guard>} />
        <Route path="*" element={<section className="empty"><h1>Page not found</h1><Link to="/">Back to catalogue</Link></section>} />
      </Routes>
    </main>
    <footer><div className="shell"><span className="wordmark">Lot<span>&amp;</span>Loom</span><span>Demo marketplace · Payments are simulated</span></div></footer>
  </>;
}

const root = document.getElementById('root');
if (root) createRoot(root).render(<BrowserRouter><App /></BrowserRouter>);
