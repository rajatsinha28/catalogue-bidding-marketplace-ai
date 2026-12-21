import { expect, test, type APIRequestContext, type Page } from '@playwright/test';

const password = 'DemoMarket2026!';

async function signIn(request: APIRequestContext, email: string) {
  const response = await request.post('/api/auth/login', { data: { email, password } });
  expect(response.ok(), await response.text()).toBeTruthy();
}

test('two browsers see one accepted equal bid, including anti-sniping', async ({ browser, request }) => {
  await signIn(request, 'seller@example.com');
  const response = await request.post('/api/admin/products', { data: {
    title: 'Concurrent auction test', description: 'Fresh test listing isolated from the demo auctions.',
    category: 'furniture', listing_type: 'auction', starting_price: '100', reserve_price: '100',
    minimum_increment: '10', starts_at: new Date(Date.now() - 60_000).toISOString(),
    ends_at: new Date(Date.now() + 60_000).toISOString(), stock: 1,
  } });
  expect(response.status(), await response.text()).toBe(201);
  const product = await response.json();
  const buyers = await Promise.all([browser.newContext(), browser.newContext()]);
  try {
    const pages = await Promise.all(buyers.map(async (context, index) => {
      await signIn(context.request, index === 0 ? 'rohan@example.com' : 'anika@example.com');
      const page = await context.newPage();
      await page.goto('/products/' + product.id);
      await expect(page.getByText(/Live updates connected/)).toBeVisible();
      await page.getByLabel('Bid amount (₹)').fill('150');
      return page;
    }));
    async function bid(page: Page) {
      const [result] = await Promise.all([
        page.waitForResponse(reply => reply.url().endsWith('/bids') && reply.request().method() === 'POST'),
        page.getByRole('button', { name: 'Place bid' }).click(),
      ]);
      return result.status();
    }
    const statuses = await Promise.all(pages.map(bid));
    expect([...statuses].sort()).toEqual([200, 409]);
    const loser = pages[statuses.indexOf(409)];
    await expect(loser.getByTestId('current-price')).toHaveText('₹150', { timeout: 2000 });
    await expect(loser.getByRole('alert')).toHaveText(/minimum accepted bid/, { timeout: 2000 });
    const updated = await (await request.get('/api/products/' + product.id)).json();
    expect(Date.parse(updated.ends_at) - Date.parse(product.ends_at)).toBe(120_000);
    const bids = await (await request.get('/api/products/' + product.id + '/bids')).json();
    expect(bids).toHaveLength(1);
    expect(bids[0].bidder).toMatch(/^.\*{3}.$/);
  } finally {
    await Promise.all(buyers.map(context => context.close()));
  }
});

test('buyer signs up, checks out and sees the order at mobile width', async ({ page, request }) => {
  await signIn(request, 'seller@example.com');
  const response = await request.post('/api/admin/products', { data: {
    title: 'Checkout test item', description: 'A fresh one-unit product.', category: 'furniture',
    listing_type: 'fixed', price: '250', stock: 1,
  } });
  expect(response.status(), await response.text()).toBe(201);
  const product = await response.json();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Shop & bid.' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  if (process.env.MARKETPLACE_SCREENSHOT) {
    await page.screenshot({ path: process.env.MARKETPLACE_SCREENSHOT, fullPage: false });
  }
  await page.goto('/signup?next=/products/' + product.id);
  await page.getByLabel('Name').fill('Test Buyer');
  await page.getByLabel('Email').fill('buyer-' + Date.now() + '@example.com');
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Create account' }).click();
  await page.getByRole('button', { name: 'Add to cart' }).click();
  await page.getByRole('link', { name: 'View cart' }).click();
  await page.getByRole('button', { name: 'Proceed to checkout' }).click();
  await page.getByRole('checkbox', { name: 'Confirm simulated payment' }).check();
  await page.getByRole('button', { name: 'Pay ₹250' }).click();
  await page.getByRole('link', { name: 'View orders' }).click();
  await expect(page.getByRole('link', { name: product.title })).toBeVisible();
  await expect(page.getByText('Mock payment complete')).toBeVisible();
});

test('seller creates and edits a listing through the studio', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/');
  await expect(page.locator('.hero-image img')).toBeVisible();
  if (process.env.MARKETPLACE_DESKTOP_SCREENSHOT) {
    await page.screenshot({ path: process.env.MARKETPLACE_DESKTOP_SCREENSHOT, fullPage: false });
  }
  await signIn(page.request, 'seller@example.com');
  await page.goto('/seller/new');
  await page.getByLabel('Title').fill('Seller workflow test');
  await page.getByLabel('Description').fill('Solid oak, with light marks on the top.');
  await page.getByLabel('Category').selectOption('furniture');
  await page.getByLabel('Price (₹)').fill('750');
  await page.getByRole('button', { name: 'Save listing' }).click();
  await expect(page.getByRole('heading', { name: 'Seller workflow test' })).toBeVisible();
  await page.getByRole('link', { name: 'Edit listing' }).click();
  await page.getByLabel('Title').fill('Updated seller workflow test');
  await page.getByRole('button', { name: 'Save listing' }).click();
  await expect(page.getByRole('heading', { name: 'Updated seller workflow test' })).toBeVisible();
});
