import { useEffect, useState } from 'react';
import { Photo } from './demo';

const TEXT = {
  fa: { title: 'پنل فروشنده', total: 'کل آگهی‌ها', live: 'منتشرشده', wait: 'در انتظار', sold: 'فروخته‌شده', empty: 'هنوز آگهی ندارید.', add: 'ثبت آگهی و مدیریت در ربات', loading: 'در حال دریافت…', bad: 'لینک نامعتبر یا منقضی است. در ربات دوباره /mypanel را بزنید.', toman: 'تومان',
    pending_payment: 'در انتظار پرداخت', pending_review: 'در انتظار بررسی', approved: 'تأییدشده', published: 'منتشرشده', rejected: 'ردشده', cancelled: 'لغوشده' },
  en: { title: 'Seller panel', total: 'All listings', live: 'Live', wait: 'Waiting', sold: 'Sold', empty: 'No listings yet.', add: 'Post and manage in the bot', loading: 'Loading…', bad: 'This link is invalid or expired. Send /mypanel to the bot again.', toman: 'Toman',
    pending_payment: 'Awaiting payment', pending_review: 'In review', approved: 'Approved', published: 'Live', rejected: 'Rejected', cancelled: 'Cancelled' },
};

export default function Seller({ token }) {
  const [lang, setLang] = useState(() => { try { return localStorage.getItem('lang') || 'fa'; } catch { return 'fa'; } });
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const t = TEXT[lang] || TEXT.fa;
  const n = (v) => Number(v || 0).toLocaleString(lang === 'fa' ? 'fa-IR' : 'en-US');
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === 'fa' ? 'rtl' : 'ltr';
    try { localStorage.setItem('lang', lang); } catch { /* private mode */ }
  }, [lang]);
  useEffect(() => {
    fetch('/api/seller', { headers: { 'X-Seller-Token': token, 'ngrok-skip-browser-warning': '1' } })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error()))).then(setData).catch(() => setFailed(true));
  }, [token]);

  if (failed || !data) return <main className="seller"><div className="card" role="status">{failed ? t.bad : t.loading}</div></main>;
  const count = (...s) => data.listings.filter((x) => s.includes(x.status)).length;
  return <main className="seller">
    <header><img src="/logo.png" alt="" width="52" height="52" /><div><h1>{data.shop || data.name}</h1><small>{t.title}</small></div>
      <button type="button" className="button" onClick={() => setLang(lang === 'fa' ? 'en' : 'fa')}>{lang === 'fa' ? 'EN' : 'فا'}</button></header>
    <div className="seller-stats">{[[t.total, data.listings.length], [t.live, count('published')], [t.wait, count('pending_review', 'pending_payment', 'approved')], [t.sold, count('sold')]].map(([label, value]) => <div className="card" key={label}><strong>{n(value)}</strong><span>{label}</span></div>)}</div>
    {data.listings.length === 0 && <div className="card">{t.empty}</div>}
    {data.listings.map((x) => <article className="card seller-row" key={x.id}>
      {x.has_photo && !['rejected', 'cancelled'].includes(x.status) && <Photo src={`/api/public/photos/${x.id}/0`} />}
      <div><b dir="auto">{x.brand} {x.model}</b><span dir="ltr">{x.ram} · {x.storage}</span><span>{n(x.price)} {t.toman}</span><em>{t[x.status] || x.status}</em></div>
    </article>)}
    <a className="button button-primary" href="https://t.me/fr_laptop_market_test_bot">{t.add}</a>
  </main>;
}
