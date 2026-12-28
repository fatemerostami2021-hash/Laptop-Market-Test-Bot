import { useCallback, useEffect, useState } from 'react';
import { DEMO, demoRequest, photoUrl, receiptUrl } from './demo';

const STATUS = {
  pending_payment: ['در انتظار پرداخت', 'amber'],
  pending_review: ['در انتظار بررسی', 'blue'],
  approved: ['تأییدشده؛ آماده انتشار', 'teal'],
  publishing: ['در حال انتشار', 'blue'],
  published: ['منتشرشده', 'green'],
  sold: ['فروخته‌شده', 'ink'],
  rejected: ['ردشده', 'red'],
  cancelled: ['لغوشده', 'muted'],
  expired: ['منقضی‌شده', 'muted'],
};

const money = (value) => `${Number(value || 0).toLocaleString('fa-IR')} تومان`;

async function request(path, options = {}) {
  if (DEMO) return demoRequest(path, options);
  const response = await fetch(path, { credentials: 'same-origin', ...options });
  const data = response.status === 204 ? null : await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data?.detail || 'درخواست انجام نشد.');
  return data;
}

function Status({ value }) {
  const [label, tone] = STATUS[value] || [value || 'نامشخص', 'muted'];
  return <span className={`status status-${tone}`}><i />{label}</span>;
}

function Login({ onLogin }) {
  const [username, setUsername] = useState(DEMO ? 'demo' : '');
  const [password, setPassword] = useState(DEMO ? 'demo' : '');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError('');
    try { await onLogin(username, password); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  return <main className="login-shell">
    <div className="login-art" aria-hidden="true"><div className="chip">IT</div><div className="orbit orbit-a"/><div className="orbit orbit-b"/><div className="art-caption">LAPTOP MARKET<br/><b>CONTROL ROOM</b></div></div>
    <form className="login-card" onSubmit={submit}>
      <div className="eyebrow">پنل مدیران · دسترسی محدود</div>
      <h1>بازار لپ‌تاپ</h1>
      <p>{DEMO ? 'نسخهٔ نمایشی با دادهٔ ساختگی؛ فقط دکمهٔ ورود را بزنید.' : 'برای بررسی آگهی‌ها وارد شوید.'}</p>
      <label>نام کاربری<input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required /></label>
      <label>گذرواژه<input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
      {error && <div className="form-error" role="alert">{error}</div>}
      <button className="button button-primary login-submit" disabled={busy}>{busy ? 'در حال ورود…' : 'ورود به پنل'}<span>←</span></button>
      <small>نشست پنل پس از ۸ ساعت پایان می‌یابد.</small>
    </form>
  </main>;
}

function App() {
  const [authenticated, setAuthenticated] = useState(false);
  const [csrf, setCsrf] = useState('');
  const [page, setPage] = useState('overview');
  const [dashboard, setDashboard] = useState(null);
  const [listings, setListings] = useState([]);
  const [sellers, setSellers] = useState([]);
  const [status, setStatus] = useState('');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState(null);
  const [toast, setToast] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const loadDashboard = useCallback(async () => {
    setDashboard(await request('/api/dashboard'));
  }, []);
  const loadListings = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const params = new URLSearchParams({ limit: '50' });
      if (status) params.set('status', status);
      if (query.trim()) params.set('q', query.trim());
      const data = await request(`/api/listings?${params}`);
      setListings(data.items);
    } catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }, [status, query]);

  useEffect(() => {
    request('/api/session').then((data) => {
      setCsrf(data.csrf_token || ''); setAuthenticated(data.authenticated);
    }).catch((err) => setError(err.message));
  }, []);
  useEffect(() => {
    if (!authenticated) return;
    if (page === 'overview') loadDashboard().catch((err) => setError(err.message));
    if (page === 'listings') loadListings();
    if (page === 'sellers') request('/api/sellers?limit=50').then((data) => setSellers(data.items)).catch((err) => setError(err.message));
  }, [authenticated, page, loadDashboard, loadListings]);

  async function login(username, password) {
    const data = await request('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify({ username, password }) });
    setCsrf(data.csrf_token); setAuthenticated(true);
  }
  async function logout() {
    await request('/api/logout', { method: 'POST', headers: { 'X-CSRF-Token': csrf } });
    setAuthenticated(false); setDashboard(null); setSelected(null);
  }
  async function mutate(path, body) {
    return request(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: body ? JSON.stringify(body) : undefined });
  }
  async function approve(listing) {
    if (!window.confirm(`آگهی شمارهٔ ${listing.id} تأیید و برای انتشار فرستاده شود؟`)) return;
    try {
      const result = await mutate(`/api/listings/${listing.id}/approve`);
      setToast(result.publication === 'published' ? 'آگهی تأیید و منتشر شد.' : 'آگهی تأیید شد و در صف انتشار است.');
      setSelected(null); await Promise.all([loadListings(), loadDashboard()]);
    } catch (err) { setError(err.message); }
  }
  async function reject(listing) {
    const reason = window.prompt(`دلیل رد آگهی شمارهٔ ${listing.id} را بنویسید:`);
    if (!reason) return;
    try {
      await mutate(`/api/listings/${listing.id}/reject`, { reason });
      setToast('آگهی رد شد و دلیل برای فروشنده فرستاده شد.');
      setSelected(null); await Promise.all([loadListings(), loadDashboard()]);
    } catch (err) { setError(err.message); }
  }

  if (!authenticated) return <Login onLogin={login} />;
  const counts = dashboard?.counts || {};
  const reviewCount = (counts.pending_review || 0) + (counts.pending_payment || 0);

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark">L<span>.</span></div><div><b>بازار لپ‌تاپ</b><small>اتاق مدیریت</small></div></div>
      <div className="side-label">مدیریت بازار</div>
      <nav>
        <button className={page === 'overview' ? 'nav-item active' : 'nav-item'} onClick={() => setPage('overview')}><span className="nav-icon">▦</span>نمای کلی</button>
        <button className={page === 'listings' ? 'nav-item active' : 'nav-item'} onClick={() => setPage('listings')}><span className="nav-icon">▤</span>آگهی‌ها{reviewCount > 0 && <em>{reviewCount.toLocaleString('fa-IR')}</em>}</button>
        <button className={page === 'sellers' ? 'nav-item active' : 'nav-item'} onClick={() => setPage('sellers')}><span className="nav-icon">♙</span>فروشنده‌ها</button>
      </nav>
      <div className="sidebar-footer"><div className="online-dot"/>سامانه فعال<span>نسخهٔ آزمایشی</span></div>
    </aside>
    <main className="main-area">
      <header className="topbar"><div><div className="crumb">بازار لپ‌تاپ <span>/</span> {page === 'overview' ? 'نمای کلی' : page === 'listings' ? 'آگهی‌ها' : 'فروشنده‌ها'}</div><h1>{page === 'overview' ? 'سلام، مدیر' : page === 'listings' ? 'مدیریت آگهی‌ها' : 'فروشنده‌ها'}</h1></div><div className="top-actions"><span className="today-tag">محیط آزمایشی</span><button className="avatar" title="خروج از پنل" onClick={logout}>خ</button></div></header>
      {error && <div className="notice notice-error" role="alert">{error}<button onClick={() => setError('')}>×</button></div>}
      {toast && <div className="notice notice-ok" role="status">{toast}<button onClick={() => setToast('')}>×</button></div>}

      {page === 'overview' && <section className="content">
        <div className="welcome-strip"><div><span className="eyebrow">وضعیت امروز</span><h2>هر آگهی، یک تصمیم روشن.</h2><p>صف بررسی را ببین و نتیجه را مستقیم به فروشنده برسان.</p></div><div className="welcome-stamp"><span>پنل</span><b>LIVE</b></div></div>
        <div className="metric-grid">
          <Metric label="منتظر بررسی" value={reviewCount} icon="◷" tone="amber" onClick={() => { setStatus('pending_review'); setPage('listings'); }} />
          <Metric label="آماده انتشار" value={counts.approved || 0} icon="↗" tone="blue" onClick={() => { setStatus('approved'); setPage('listings'); }} />
          <Metric label="منتشرشده" value={counts.published || 0} icon="▣" tone="green" onClick={() => { setStatus('published'); setPage('listings'); }} />
          <Metric label="فروخته‌شده" value={counts.sold || 0} icon="✓" tone="ink" onClick={() => { setStatus('sold'); setPage('listings'); }} />
        </div>
        <section className="panel latest-panel"><div className="section-head"><div><span className="eyebrow">تازه‌ترین تغییرها</span><h2>آخرین آگهی‌ها</h2></div><button className="text-button" onClick={() => { setStatus(''); setPage('listings'); }}>دیدن همه <span>←</span></button></div>
          <div className="latest-list">{(dashboard?.latest || []).map((row) => <button className="latest-row" key={row.id} onClick={() => { setStatus(''); setPage('listings'); }}><div className="listing-id">#{String(row.id).padStart(3, '0')}</div><div className="latest-name"><b>{row.brand} {row.model}</b><small>{row.photo_count} عکس · {money(row.price)}</small></div><Status value={row.status} /><span className="row-arrow">←</span></button>)}</div>
        </section>
      </section>}

      {page === 'listings' && <section className="content">
        <div className="list-toolbar"><div className="search-box"><span>⌕</span><input placeholder="جست‌وجو در برند یا مدل…" value={query} onChange={(e) => setQuery(e.target.value)} /></div><select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="فیلتر وضعیت"><option value="">همهٔ وضعیت‌ها</option>{Object.entries(STATUS).map(([key, [label]]) => <option value={key} key={key}>{label}</option>)}</select><button className="button button-light" onClick={loadListings}>به‌روزرسانی</button></div>
        <section className="panel table-panel"><div className="table-heading"><div><span className="eyebrow">فهرست بازار</span><h2>آگهی‌ها <small>{listings.length.toLocaleString('fa-IR')}</small></h2></div><span className="result-note">برای دیدن عکس و بررسی، یک ردیف را باز کن.</span></div>
          {loading ? <div className="empty-state">در حال دریافت آگهی‌ها…</div> : listings.length === 0 ? <div className="empty-state"><b>آگهی‌ای پیدا نشد</b><span>فیلتر را عوض کن یا دوباره بارگذاری کن.</span></div> : <div className="table-scroll"><table><thead><tr><th>آگهی</th><th>قیمت</th><th>فروشنده</th><th>ثبت شده</th><th>وضعیت</th><th/></tr></thead><tbody>{listings.map((row) => <tr key={row.id} onClick={() => setSelected(row)}><td><div className="table-item"><div className="table-photo">{row.photo_count ? <img alt="" src={photoUrl(row.id, 0)} /> : '▧'}</div><div><b>{row.fields.brand} {row.fields.model}</b><small>آگهی #{row.id} · {row.photo_count} عکس</small></div></div></td><td>{money(row.fields.price)}</td><td>{row.seller_username ? `@${row.seller_username}` : `شناسه ${row.seller_id ?? '—'}`}</td><td>{new Date(row.created_at).toLocaleDateString('fa-IR')}</td><td><Status value={row.status}/></td><td><button className="open-row" aria-label={`بازکردن آگهی ${row.id}`}>←</button></td></tr>)}</tbody></table></div>}
        </section>
      </section>}

      {page === 'sellers' && <section className="content"><section className="panel table-panel"><div className="table-heading"><div><span className="eyebrow">حساب‌های ثبت‌شده</span><h2>فروشنده‌ها <small>{sellers.length.toLocaleString('fa-IR')}</small></h2></div><span className="result-note">شمارهٔ تماس خصوصی در این فهرست نمایش داده نمی‌شود.</span></div><div className="table-scroll"><table><thead><tr><th>فروشنده</th><th>شناسهٔ تلگرام</th><th>عضویت</th></tr></thead><tbody>{sellers.map((seller) => <tr key={seller.id}><td><div className="seller-name"><span className="seller-avatar">ف</span><b>{seller.username ? `@${seller.username}` : `فروشنده ${seller.id}`}</b></div></td><td className="mono">{seller.telegram_id}</td><td>{seller.joined_at ? new Date(seller.joined_at).toLocaleDateString('fa-IR') : '—'}</td></tr>)}</tbody></table></div></section></section>}
    </main>
    {selected && <ListingModal listing={selected} onClose={() => setSelected(null)} onApprove={() => approve(selected)} onReject={() => reject(selected)} />}
  </div>;
}

function Metric({ label, value, icon, tone, onClick }) {
  return <button className={`metric-card metric-${tone}`} onClick={onClick}><div className="metric-top"><span>{label}</span><b>{icon}</b></div><strong>{Number(value).toLocaleString('fa-IR')}</strong><small>مشاهدهٔ فهرست <span>←</span></small></button>;
}

function ListingModal({ listing, onClose, onApprove, onReject }) {
  const fields = listing.fields || {};
  const reviewable = listing.status === 'pending_review';
  const [photo, setPhoto] = useState(0);
  useEffect(() => {
    function key(event) { if (event.key === 'Escape') onClose(); }
    window.addEventListener('keydown', key); return () => window.removeEventListener('keydown', key);
  }, [onClose]);
  return <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}><section className="detail-modal" role="dialog" aria-modal="true" aria-label={`جزئیات آگهی ${listing.id}`}>
    <header className="modal-head"><div><span className="eyebrow">پروندهٔ آگهی</span><h2>آگهی #{listing.id}</h2></div><button className="close-button" onClick={onClose} aria-label="بستن">×</button></header>
    <div className="modal-scroll"><div className="detail-photo">{listing.photo_count > 0 && <img alt="عکس آگهی" src={photoUrl(listing.id, photo)} />}{listing.photo_count > 1 && <div className="photo-nav">{Array.from({ length: listing.photo_count }, (_, i) => <button className={photo === i ? 'selected' : ''} key={i} onClick={() => setPhoto(i)}>{(i + 1).toLocaleString('fa-IR')}</button>)}</div>}</div>
      <div className="detail-status"><Status value={listing.status}/><span>ثبت {new Date(listing.created_at).toLocaleString('fa-IR')}</span></div>
      <h3>{fields.brand} {fields.model}</h3><div className="spec-grid"><Spec label="رم" value={fields.ram}/><Spec label="حافظه" value={fields.storage}/><Spec label="وضعیت" value={fields.condition}/><Spec label="قیمت" value={money(fields.price)}/><Spec label="تماس عمومی آگهی" value={fields.contact}/><Spec label="فروشنده" value={listing.seller_username ? `@${listing.seller_username}` : `شناسه ${listing.seller_id ?? '—'}`}/></div>
      {listing.reject_reason && <div className="reject-note">دلیل رد قبلی: {listing.reject_reason}</div>}
      {listing.has_receipt && listing.pending_payment_id && <div className="receipt-box"><div><b>رسید پرداخت</b><small>فقط برای بررسی مدیران</small></div><img src={receiptUrl(listing.id, listing.pending_payment_id)} alt="رسید پرداخت" /></div>}
    </div>
    {reviewable && <footer className="modal-actions"><button className="button button-danger" onClick={onReject}>رد با دلیل</button><button className="button button-primary" onClick={onApprove}>تأیید و انتشار <span>↗</span></button></footer>}
  </section></div>;
}

function Spec({ label, value }) { return <div className="spec-cell"><small>{label}</small><b>{value || '—'}</b></div>; }

export default App;
