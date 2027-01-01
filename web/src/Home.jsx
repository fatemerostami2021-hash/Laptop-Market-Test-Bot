import { LOCALE } from './lang';
import { useCallback, useEffect, useRef, useState } from 'react';
import gsap from 'gsap';
import './home.css';
import { DEMO } from './demo';
import Prefs from './Prefs';

const fa = (n) => Number(n || 0).toLocaleString(LOCALE);
const KINDS = { '/start': 'استارت ربات', join: 'عضو جدید گروه', leave: 'خروج از گروه', registered: 'ثبت‌نام کامل', listing: 'ثبت آگهی', receipt: 'ارسال رسید', offer: 'آفر در گروه', warning: 'اخطار' };
const BOT = [
  ['ثبت‌نام فروشنده', 'رضایت، نام، شماره و فروشگاه', []],
  ['قوانین گروه', 'قالب آفر و حذف پیام نامعتبر', ['enforce_rules', 'exempt_admins', 'offer_start_hour', 'offer_end_hour', 'max_offers_per_day', 'duplicate_window_days']],
  ['اخطار و سکوت', 'اخطار خودکار و محدودیت', ['max_warnings', 'mute_hours']],
  ['آگهی و پرداخت', 'فرم، عکس، رسید و تأیید مدیر', ['listing_fee_toman']],
  ['گزارش‌ها', 'گزارش خودکار برای مدیران', ['reports_enabled', 'report_hour']],
];

const BOT_URL = 'https://t.me/fr_laptop_market_test_bot';
const STEPS = ['ربات را در تلگرام باز کنید', 'دکمهٔ Start را بزنید', 'ثبت‌نام کنید و آگهی بسازید', 'مدیر در همین پنل آن را می‌بیند و آمارش ثبت می‌شود'];
const COLORS = ['#ff7a00', '#ff9d2e', '#ffc16b', '#c25a00', '#3ecf6e', '#7a4a1e'];

function Donut({ events }) {
  const totals = Object.entries(events.reduce((a, e) => { const k = KINDS[e.kind] || 'دکمه‌ها'; a[k] = (a[k] || 0) + 1; return a; }, {})).sort((a, b) => b[1] - a[1]).slice(0, 6);
  const sum = totals.reduce((a, [, n]) => a + n, 0) || 1;
  let at = 0;
  return <div className="card"><h2>سهم هر فعالیت</h2><div className="donut-row">
    <svg viewBox="0 0 42 42" role="img" aria-label="نمودار دایره‌ای فعالیت‌ها">{totals.map(([k, n], i) => { const part = (n / sum) * 100; const offset = 25 - at; at += part; return <circle key={k} cx="21" cy="21" r="15.9" fill="none" strokeWidth="6" stroke={COLORS[i]} strokeDasharray={`${part - 0.6} ${100 - part + 0.6}`} strokeDashoffset={offset} />; })}</svg>
    <ul>{totals.map(([k, n], i) => <li key={k}><i style={{ background: COLORS[i] }} />{k}<b>{fa(Math.round((n / sum) * 100))}٪</b></li>)}</ul>
  </div></div>;
}

// Greets the admin once each time the app is opened.
function Welcome({ counts }) {
  const [open, setOpen] = useState(() => { try { return !sessionStorage.getItem('welcomed'); } catch { return true; } });
  const ref = useRef(null);
  useEffect(() => { if (open && ref.current && !ref.current.open) ref.current.showModal(); }, [open]);
  if (!open) return null;
  const close = () => { try { sessionStorage.setItem('welcomed', '1'); } catch { /* private mode */ } setOpen(false); };
  return <dialog className="welcome" ref={ref} onClose={close} aria-labelledby="welcome-title">
    <Prefs />
    <img src="/logo.png" alt="" width="84" height="84" />
    <h2 id="welcome-title">خوش آمدید</h2>
    <p>{fa(counts.starters)} استارت · {fa(counts.registered)} ثبت‌نام · {fa(counts.listings)} آگهی</p>
    {DEMO ? <>
      <a className="button button-primary" href="/?admin">ادمین</a>
      <a className="button" href={`${BOT_URL}?start=panel`} target="_blank" rel="noopener noreferrer">فروشنده</a>
      <button type="button" className="button" onClick={close}>مهمان</button>
    </> : <button type="button" className="button button-primary" onClick={close}>ورود به پنل</button>}
    <a href={BOT_URL} target="_blank" rel="noopener noreferrer">باز کردن ربات</a>
  </dialog>;
}

export default function Home({ request, csrf }) {
  const [data, setData] = useState(null);
  const [filter, setFilter] = useState('');
  const [error, setError] = useState('');
  const load = useCallback(() => request('/api/overview').then((d) => { setData(d); setError(''); }).catch((e) => setError(e.message)), [request]);
  useEffect(() => { load(); const timer = setInterval(() => document.hidden || load(), 20000); return () => clearInterval(timer); }, [load]);

  async function save(name, value) {
    if (name === 'enforce_rules' && value === 'on' && !window.confirm('پیام‌های نامعتبر واقعاً حذف شوند؟')) return;
    try {
      await request('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify({ name, value }) });
      await load();
    } catch (e) { setError(e.message); }
  }

  const root = useRef(null);
  const globe = useRef(null);
  const ready = Boolean(data);
  useEffect(() => {
    if (!ready) return undefined;
    let stop = () => {}; let gone = false;
    import('./Scene').then(({ mountScene }) => { if (!gone) stop = mountScene(globe.current); });
    const context = gsap.context(() => {
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
      gsap.from('.card', { y: 40, opacity: 0, duration: 0.7, stagger: 0.07, ease: 'power3.out', clearProps: 'all' });
      gsap.from('.chart i, .stairs i', { scaleY: 0, transformOrigin: 'bottom', duration: 1, delay: 0.3, stagger: 0.06, ease: 'back.out(1.6)' });
      gsap.from('.donut-row svg', { rotation: -180, scale: 0.4, transformOrigin: '50% 50%', duration: 1.2, ease: 'power3.out' });
    }, root);
    return () => { gone = true; stop(); context.revert(); };
  }, [ready]);

  if (!data) return <section className="content">{error || 'در حال دریافت…'}</section>;
  const c = data.counts;
  const max = Math.max(1, ...data.daily.map((d) => d.count));
  const events = data.events.filter((e) => !filter || e.kind === filter);
  const funnel = [['استارت', c.starters], ['ثبت‌نام', c.registered], ['آگهی', c.listings]];
  const top = Math.max(1, ...funnel.map(([, n]) => n));
  return <section className="content home" ref={root}>
    <Welcome counts={c} />
    {error && <div className="notice notice-error" role="alert">{error}</div>}
    <nav className="tiles" aria-label="آمار سریع">{[['استارت', c.starters, '/start'], ['ثبت‌نام', c.registered, 'registered'], ['کاربران', c.users, ''], ['آگهی', c.listings, 'listing']].map(([l, v, k]) =>
      <button type="button" key={l} aria-pressed={filter === k} onClick={() => { setFilter(k); document.getElementById('feed').scrollIntoView({ behavior: 'smooth' }); }}><b>{fa(v)}</b><span>{l}</span></button>)}</nav>
    <div className="home-top">
      <div className="card"><h2>فعالیت ۷ روز اخیر</h2><div className="chart">{data.daily.map((d) => <div key={d.date}><b>{fa(d.count)}</b><i style={{ height: `${(d.count / max) * 120}px` }} /><small>{new Date(d.date).toLocaleDateString(LOCALE, { weekday: 'short' })}</small></div>)}</div></div>
    </div>
    <div className="home-top">
      <div className="card"><h2>مسیر کاربر</h2><div className="stairs">{funnel.map(([l, n]) => <div key={l}><b>{fa(n)}</b><i style={{ height: `${(n / top) * 160}px` }} /><span>{l}</span></div>)}</div></div>
      <Donut events={data.events} />
    </div>
    <div className="card" id="feed"><div className="head"><h2>فعالیت زندهٔ ربات</h2>
      <select aria-label="نوع فعالیت" value={filter} onChange={(e) => setFilter(e.target.value)}><option value="">همه</option>{Object.entries(KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
      <div className="scroll"><table><thead><tr><th>رویداد</th><th>کاربر</th><th>زمان</th></tr></thead><tbody>
        {events.map((e, i) => <tr key={i}><td>{KINDS[e.kind] || (e.kind.startsWith('button:') ? `دکمه: ${e.kind.slice(7)}` : e.kind)}</td><td dir="ltr">{e.name || '—'}</td><td>{new Date(e.at).toLocaleString(LOCALE)}</td></tr>)}
      </tbody></table>{events.length === 0 && <p>هنوز رویدادی ثبت نشده است.</p>}</div>
    </div>
    <h2>بخش‌های ربات و کنترل آن‌ها</h2>
    <div className="modules">{BOT.map(([title, about, keys]) => <div className="card" key={title}><h3>{title}</h3><p>{about}</p>
      {keys.map((k) => data.settings[k] && (typeof data.settings[k].value === 'boolean'
        ? <label key={k}><span>{data.settings[k].label}</span><button type="button" role="switch" aria-checked={data.settings[k].value} className="switch" onClick={() => save(k, data.settings[k].value ? 'off' : 'on')} /></label>
        : <label key={k}><span>{data.settings[k].label}</span><input key={data.settings[k].value} type="number" defaultValue={data.settings[k].value} onBlur={(e) => e.target.value !== String(data.settings[k].value) && save(k, e.target.value)} /></label>))}
    </div>)}</div>
    <div className="card hero"><div><h2>ربات بازار دیجیتال را امتحان کنید</h2>
      <ol>{STEPS.map((step) => <li key={step}>{step}</li>)}</ol>
      <a className="button button-primary" href={BOT_URL} target="_blank" rel="noopener noreferrer">باز کردن ربات در تلگرام</a>
      {DEMO && <p>این صفحه زنده است. نام‌ها پنهان می‌شوند. <a href="/?admin">ورود مدیر</a></p>}</div>
      <div className="globe" ref={globe} aria-hidden="true" /></div>
  </section>;
}
