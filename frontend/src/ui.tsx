import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { money, types, type Product } from './api';

export function Notice({ children, error = false }: { children?: ReactNode; error?: boolean }) {
  return children ? <p className={error ? 'notice error' : 'notice'} role={error ? 'alert' : 'status'}>{children}</p> : null;
}

export function Photo({ src, alt, className = '' }: { src?: string; alt: string; className?: string }) {
  return <div className={'photo ' + className}>
    {src ? <img src={src} alt={alt} loading="lazy" /> : <span>No photo</span>}
  </div>;
}

export function priceLabel(product: Product) {
  if (product.listing_type === 'fixed') return 'Price';
  if (product.status === 'sold') return 'Winning bid';
  if (product.current_bid) return 'Current bid';
  return 'Starting bid';
}

export function statusLabel(product: Product, now: number) {
  if (product.status === 'sold') return 'Auction sold';
  if (product.status === 'no_sale') return 'Closed · no sale';
  if (product.status === 'purchased') return 'Purchased';
  if (product.listing_type === 'fixed') return product.stock > 0 ? 'In stock' : 'Out of stock';
  if (product.starts_at && Date.parse(product.starts_at) > now) return 'Scheduled';
  if (product.ends_at && Date.parse(product.ends_at) <= now) return 'Auction ended';
  return 'Live auction';
}

export function ProductCard({ product, category }: { product: Product; category?: string }) {
  const status = statusLabel(product, Date.parse(product.server_time));
  return <Link className="product-card" to={'/products/' + product.id}>
    <div className="card-visual">
      <Photo src={product.images[0]} alt="" />
      <span className={'pill ' + (status === 'Live auction' ? 'live' : '')}>
        {product.listing_type === 'fixed' && product.stock > 0 ? types.fixed : status}
      </span>
    </div>
    <div className="card-content">
      <span className="muted small">{category || product.category}</span>
      <h3>{product.title}</h3>
      <div className="card-price"><span>{priceLabel(product)}<strong>{money(product.display_price)}</strong></span>
        {product.ends_at && status === 'Live auction' &&
          <span className="muted">{product.bid_count} {product.bid_count === 1 ? 'bid' : 'bids'}</span>}
      </div>
    </div>
  </Link>;
}
