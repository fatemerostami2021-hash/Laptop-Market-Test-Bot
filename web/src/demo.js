// Fake data for the public demo. Nothing leaves the browser; a refresh resets it.
export const DEMO = import.meta.env.VITE_DEMO === 'true';

const art = (title, hue) => 'data:image/svg+xml,' + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="hsl(${hue},35%,22%)"/><rect x="90" y="70" width="220" height="135" rx="10" fill="hsl(${hue},45%,70%)"/><rect x="60" y="210" width="280" height="14" rx="7" fill="#ddd"/><text x="200" y="265" fill="#fff" font-size="22" text-anchor="middle" font-family="sans-serif">${title}</text></svg>`);

const row = (id, brand, model, price, status, hue) => ({
  id, status, hue, photo_count: 2, seller_username: `demo_seller_${id}`, seller_id: id,
  created_at: new Date(Date.now() - (10 - id) * 36e5).toISOString(),
  has_receipt: true, pending_payment_id: id,
  fields: { brand, model, price, ram: '16GB', storage: '512GB SSD', condition: 'استوک', contact: '09120000000' },
});

const listings = [
  row(6, 'Lenovo', 'ThinkPad T14', 41500000, 'pending_review', 210),
  row(5, 'Dell', 'Latitude 7420', 38000000, 'pending_review', 160),
  row(4, 'HP', 'EliteBook 840', 36500000, 'approved', 30),
  row(3, 'Asus', 'ZenBook 14', 52000000, 'published', 280),
  row(2, 'Apple', 'MacBook Air M1', 61000000, 'sold', 340),
];

export const photoUrl = (id, i) => {
  if (!DEMO) return `/api/listings/${id}/photos/${i}`;
  const r = listings.find((x) => x.id === id);
  return art(`${r.fields.model} - ${i + 1}`, r.hue + i * 25);
};
export const receiptUrl = (id, payment) => (DEMO ? art('DEMO RECEIPT', 120) : `/api/listings/${id}/receipts/${payment}`);

export async function demoRequest(path, options = {}) {
  const url = new URL(path, 'http://demo');
  const [, , name, id, action] = url.pathname.split('/');
  if (name === 'session') return { authenticated: false, csrf_token: 'demo' };
  if (name === 'login') return { csrf_token: 'demo' };
  if (name === 'logout') return null;
  if (name === 'sellers') return { items: listings.map((r) => ({ id: r.id, username: r.seller_username, telegram_id: 100000000 + r.id, joined_at: r.created_at })) };
  if (name === 'dashboard') {
    const counts = {};
    listings.forEach((r) => { counts[r.status] = (counts[r.status] || 0) + 1; });
    return { counts, latest: listings.map((r) => ({ id: r.id, status: r.status, photo_count: r.photo_count, ...r.fields })) };
  }
  if (action) {
    const r = listings.find((x) => x.id === Number(id));
    if (action === 'approve') { r.status = 'published'; return { publication: 'published' }; }
    r.status = 'rejected';
    r.reject_reason = JSON.parse(options.body).reason;
    return {};
  }
  const status = url.searchParams.get('status');
  const q = (url.searchParams.get('q') || '').toLowerCase();
  return { items: listings.filter((r) => (!status || r.status === status) && `${r.fields.brand} ${r.fields.model}`.toLowerCase().includes(q)).map((r) => ({ ...r })) };
}
