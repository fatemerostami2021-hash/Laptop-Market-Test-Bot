import { LOCALE } from './lang';
import { useEffect, useState } from 'react';
import './stats.css';
import { CATEGORIES } from './categories';

const fa = (n) => Number(n || 0).toLocaleString(LOCALE);
const REASONS = { invalid: 'قالب نادرست', outside_hours: 'خارج از ساعت', limit: 'سقف روزانه', duplicate: 'تکراری', unknown: 'نامشخص' };

function Bars({ title, rows }) {
  const max = Math.max(1, ...rows.map(([, n]) => n));
  return <section className="panel stat-card"><h2>{title}</h2>{rows.length === 0 && <p>داده‌ای نیست.</p>}
    {rows.map(([label, n]) => <div className="bar-row" key={label}><span>{label}</span><div><i style={{ width: `${(n / max) * 100}%` }} /></div><b>{fa(n)}</b></div>)}
  </section>;
}

export default function Stats({ request }) {
  const [days, setDays] = useState(7);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let live = true;
    setError('');
    request(`/api/stats?days=${days}`).then((d) => live && setData(d)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [days, request]);

  if (error) return <section className="content"><div className="notice notice-error" role="alert">{error}</div></section>;
  if (!data) return <section className="content">در حال دریافت آمار…</section>;
  const t = data.totals;
  const max = Math.max(1, ...data.daily.map((d) => d.listings + d.offers));
  const cards = [['آگهی ثبت‌شده', fa(t.listings)], ['فروخته‌شده', fa(t.sold)], ['ارزش فروش (تومان)', fa(t.sold_value)], ['آفر گروه', fa(t.offers)], ['آفر ردشده', fa(t.rejected_offers)]];
  return <section className="content">
    <div className="range">{[7, 30, 90].map((n) => <button key={n} className={`button ${days === n ? 'button-primary' : 'button-light'}`} onClick={() => setDays(n)}>{fa(n)} روز</button>)}</div>
    <div className="kpis">{cards.map(([label, value]) => <div className="panel stat-card" key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
    <section className="panel stat-card"><h2>فعالیت روزانه (آگهی + آفر)</h2>
      <div className="columns">{data.daily.map((d) => <i key={d.date} title={`${new Date(d.date).toLocaleDateString(LOCALE)}: ${fa(d.listings + d.offers)}`} style={{ height: `${((d.listings + d.offers) / max) * 100}%` }} />)}</div>
    </section>
    <Bars title="آگهی هر دسته" rows={(data.categories || []).map(([k, n]) => [CATEGORIES[k] || k, n])} />
    <div className="two"><Bars title="برندهای پرآگهی" rows={data.brands} /><Bars title="دلایل رد آفر" rows={data.reasons.map(([k, n]) => [REASONS[k] || k, n])} /></div>
  </section>;
}
