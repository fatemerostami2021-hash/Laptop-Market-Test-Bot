import { useEffect, useState } from 'react';

const read = (key, fallback) => { try { return localStorage.getItem(key) || fallback; } catch { return fallback; } };
const write = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private mode */ } };

export const applyTheme = () => { document.documentElement.dataset.theme = read('theme', 'dark'); };

const Iran = () => <svg viewBox="0 0 30 20" aria-hidden="true"><path fill="#239f40" d="M0 0h30v7H0z" /><path fill="#fff" d="M0 7h30v6H0z" /><path fill="#da0000" d="M0 13h30v7H0z" /><g fill="none" stroke="#da0000" strokeWidth=".7" strokeLinecap="round"><path d="M15 7.6v4.8M13.6 8.2c-1.4 1.2-1 3.6 .8 4M16.4 8.2c1.4 1.2 1 3.6-.8 4M12.600 8c-1.600 2-.6 4.100 1.200 4.600M17.400 8c1.6 2 .6 4.100-1.200 4.600" /></g></svg>;
const Britain = () => <svg viewBox="0 0 30 20" aria-hidden="true"><path fill="#012169" d="M0 0h30v20H0z" /><path stroke="#fff" strokeWidth="4" d="M0 0l30 20M30 0L0 20" /><path stroke="#c8102e" strokeWidth="1.5" d="M0 0l30 20M30 0L0 20" /><path stroke="#fff" strokeWidth="6" d="M15 0v20M0 10h30" /><path stroke="#c8102e" strokeWidth="3.5" d="M15 0v20M0 10h30" /></svg>;

export default function Prefs({ className = '' }) {
  const [theme, setTheme] = useState(() => read('theme', 'dark'));
  const lang = read('lang', 'fa');
  useEffect(() => {
    const sync = () => setTheme(read('theme', 'dark'));
    window.addEventListener('theme', sync);
    return () => window.removeEventListener('theme', sync);
  }, []);
  const choose = (next) => { if (next !== lang) { write('lang', next); window.location.reload(); } };
  const flip = () => { const next = theme === 'dark' ? 'light' : 'dark'; write('theme', next); setTheme(next); applyTheme(); window.dispatchEvent(new Event('theme')); };
  return <div className={`prefs ${className}`}>
    <button type="button" aria-label="فارسی" aria-pressed={lang === 'fa'} onClick={() => choose('fa')}><Iran /></button>
    <button type="button" aria-label="English" aria-pressed={lang === 'en'} onClick={() => choose('en')}><Britain /></button>
    <button type="button" aria-label={theme === 'dark' ? 'حالت روشن' : 'حالت تیره'} onClick={flip}>{theme === 'dark' ? '☀️' : '🌙'}</button>
  </div>;
}
