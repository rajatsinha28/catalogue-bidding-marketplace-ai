import { mkdir, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';

const root = fileURLToPath(new URL('../', import.meta.url));
const selectedCategories = {
  furniture: 5,
  laptops: 5,
  'home-decoration': 5,
  'sports-accessories': 7,
  'mens-watches': 6,
  'mobile-accessories': 6,
};

async function get(url) {
  const response = await fetch(url, { signal: AbortSignal.timeout(30_000) });
  if (!response.ok) throw new Error(url + ': ' + response.status);
  return response;
}

const source = await (await get('https://dummyjson.com/products?limit=0')).json();
const selected = Object.entries(selectedCategories).flatMap(([category, count]) =>
  source.products.filter(product => product.category === category).slice(0, count),
);
const assets = join(root, 'frontend/public/products');
await mkdir(assets, { recursive: true });
const catalogue = [];
for (let offset = 0; offset < selected.length; offset += 6) {
  const batch = await Promise.all(selected.slice(offset, offset + 6).map(async product => {
    const urls = [product.thumbnail, ...product.images.slice(0, 2)];
    const images = await Promise.all([...new Set(urls)].map(async (url, index) => {
      const sourceUrl = new URL(url);
      if (sourceUrl.origin !== 'https://cdn.dummyjson.com') throw new Error(url);
      const extension = sourceUrl.pathname.match(/\.(png|webp|jpg)$/)?.[0];
      if (!extension) throw new Error(url);
      const name = [product.id, index].join('-') + extension;
      await writeFile(join(assets, name), Buffer.from(await (await get(url)).arrayBuffer()));
      return '/products/' + name;
    }));
    return {
      id: product.id, title: product.title, description: product.description,
      category: product.category, price: Math.max(199, Math.round(product.price * 74 / 50) * 50),
      tags: product.tags, images,
      specs: Object.fromEntries([
        ['Brand', product.brand || 'Unbranded'],
        ['Dimensions', Object.values(product.dimensions).join(' × ') + ' cm'],
      ]),
    };
  }));
  catalogue.push(...batch);
}
await writeFile(join(root, 'backend/app/catalogue_data.json'), JSON.stringify(catalogue, null, 2) + '\n');
console.log('Bundled ' + catalogue.length + ' sample products');
