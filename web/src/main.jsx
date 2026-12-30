import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.jsx';
import Seller from './Seller.jsx';
import './home.css';
import { startLanguage } from './lang';
import Prefs, { applyTheme } from './Prefs';
import '@fontsource-variable/vazirmatn';
import './styles.css';
import './theme.css';

const sellerToken = window.location.hash.startsWith('#seller=') ? window.location.hash.slice(8) : '';
startLanguage();
applyTheme();
createRoot(document.getElementById('root')).render(
  <React.StrictMode>{sellerToken ? <Seller token={sellerToken} /> : <><App /><Prefs className="floating" /></>}</React.StrictMode>,
);
if ('serviceWorker' in navigator && import.meta.env.PROD) navigator.serviceWorker.register('/sw.js');
