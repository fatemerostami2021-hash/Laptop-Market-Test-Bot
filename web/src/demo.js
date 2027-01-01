import { createElement, useEffect, useState } from 'react';
// Public view (the Vercel address): live, read-only, masked data. Add ?admin to the address to sign in.
export const PUBLIC_SITE = import.meta.env.VITE_DEMO === 'true';
export const DEMO = import.meta.env.VITE_DEMO === 'true' && !new URLSearchParams(window.location.search).has('admin');

const picture = 'data:image/svg+xml,' + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="#22180f"/><rect x="100" y="80" width="200" height="120" rx="10" fill="#ff9d2e"/><rect x="70" y="205" width="260" height="12" rx="6" fill="#ddd"/></svg>');

export const photoUrl = (id, i) => (DEMO ? `/api/public/photos/${id}/${i}` : `/api/listings/${id}/photos/${i}`);
export const receiptUrl = (id, payment) => (DEMO ? picture : `/api/listings/${id}/receipts/${payment}`);

// Loaded with fetch because ngrok's free plan needs a header that <img> cannot send.
export function Photo({ src, alt = '' }) {
  const [shown, setShown] = useState(picture);
  useEffect(() => {
    let live = true;
    setShown(picture);
    fetch(src, { credentials: 'same-origin', headers: { 'ngrok-skip-browser-warning': '1' } })
      .then((r) => (r.ok && !/html|json/.test(r.headers.get('content-type') || '') ? r.blob() : null))
      .then((blob) => {
        if (!blob) return;
        const reader = new FileReader();
        reader.onload = () => { if (live) setShown(reader.result); };
        reader.readAsDataURL(new Blob([blob], { type: 'image/jpeg' }));
      })
      .catch(() => {});
    return () => { live = false; };
  }, [src]);
  return createElement('img', { src: shown, alt });
}

export async function demoRequest(path, options = {}) {
  const url = new URL(path, window.location.origin);
  const name = url.pathname.split('/')[2];
  if (name === 'session') return { authenticated: true, csrf_token: '' };
  if (name === 'logout') return null;
  if (options.method && options.method !== 'GET') throw new Error('این نمایش عمومی فقط خواندنی است. برای مدیریت وارد شوید.');
  const response = await fetch(`/api/public?days=${url.searchParams.get('days') || 7}`, { headers: { 'ngrok-skip-browser-warning': '1' } });
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) throw new Error('ارتباط با ربات برقرار نشد. کمی بعد دوباره تلاش کنید.');
  const listings = data.listings.map((r) => ({
    id: r.id, status: r.status, created_at: r.created_at, photo_count: r.photo_count, seller_username: '', seller_id: 'پنهان', has_receipt: false,
    fields: { ...r.details, category: r.category, brand: r.brand, model: r.model, price: r.price, condition: r.condition, contact: 'پنهان' },
  }));
  if (name === 'overview') return { ...data, settings: {} };
  if (name === 'stats') return data.stats;
  if (name === 'sellers') return { items: [] };
  if (name === 'dashboard') {
    const counts = {};
    listings.forEach((r) => { counts[r.status] = (counts[r.status] || 0) + 1; });
    return { counts, latest: listings.map((r) => ({ id: r.id, status: r.status, photo_count: r.photo_count, ...r.fields })) };
  }
  const status = url.searchParams.get('status');
  const q = (url.searchParams.get('q') || '').toLowerCase();
  return { items: listings.filter((r) => (!status || r.status === status) && `${r.fields.brand} ${r.fields.model}`.toLowerCase().includes(q)) };
}
