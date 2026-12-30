// English for the admin and public panel: swaps the Persian text on screen. Persian is the source.
const EN = {
  'نمای کلی': 'Overview', 'آگهی‌ها': 'Listings', 'فروشنده‌ها': 'Sellers', 'آمار': 'Stats', 'مدیریت آگهی‌ها': 'Manage listings', 'آمار و تحلیل': 'Analytics', 'سلام، مدیر': 'Hello, admin',
  'بازار لپ‌تاپ': 'Laptop Market', 'اتاق مدیریت': 'Control room', 'مدیریت بازار': 'Market', 'محیط آزمایشی': 'Test mode', 'سامانه فعال': 'System online', 'نسخهٔ آزمایشی': 'Test version',
  'استارت': 'Starts', 'ثبت‌نام': 'Sign-ups', 'کاربران': 'Users', 'آگهی': 'Listings', 'فعالیت ۷ روز اخیر': 'Last 7 days', 'مسیر کاربر': 'User journey', 'سهم هر فعالیت': 'Activity share',
  'فعالیت زندهٔ ربات': 'Live bot activity', 'رویداد': 'Event', 'کاربر': 'User', 'زمان': 'Time', 'همه': 'All', 'استارت ربات': 'Bot start', 'عضو جدید گروه': 'New member', 'خروج از گروه': 'Left group',
  'ثبت‌نام کامل': 'Registered', 'ثبت آگهی': 'New listing', 'ارسال رسید': 'Receipt sent', 'آفر در گروه': 'Group offer', 'اخطار': 'Warning', 'دکمه‌ها': 'Buttons',
  'بخش‌های ربات و کنترل آن‌ها': 'Bot modules and controls', 'ربات بازار لپ‌تاپ را امتحان کنید': 'Try the Laptop Market bot', 'باز کردن ربات در تلگرام': 'Open the bot in Telegram', 'ورود مدیر': 'Admin sign in',
  'خوش آمدید': 'Welcome', 'ادمین': 'Admin', 'مهمان': 'Guest', 'ورود به پنل': 'Enter panel', 'باز کردن ربات': 'Open the bot', 'ورود به عنوان مهمان': 'Continue as guest',
  'قیمت': 'Price', 'فروشنده': 'Seller', 'وضعیت': 'Status', 'ثبت شده': 'Created', 'رم': 'RAM', 'حافظه': 'Storage', 'در انتظار بررسی': 'In review', 'منتشرشده': 'Live', 'فروخته‌شده': 'Sold',
  'تأیید و انتشار': 'Approve and publish', 'رد با دلیل': 'Reject with reason', 'به‌روزرسانی': 'Refresh', 'همهٔ وضعیت‌ها': 'All statuses', 'فهرست بازار': 'Market list', 'پروندهٔ آگهی': 'Listing file',
};

export const lang = (() => { try { return localStorage.getItem('lang') || 'fa'; } catch { return 'fa'; } })();

function translate(node) {
  if (node.nodeType === Node.TEXT_NODE) {
    const key = node.nodeValue.trim();
    if (EN[key]) node.nodeValue = node.nodeValue.replace(key, EN[key]);
  } else node.childNodes?.forEach(translate);
}

export function startLanguage() {
  if (window.location.hash.startsWith('#seller=')) return;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'button lang-switch';
  button.textContent = lang === 'fa' ? 'EN' : 'فا';
  button.onclick = () => {
    try { localStorage.setItem('lang', lang === 'fa' ? 'en' : 'fa'); } catch { return; }
    window.location.reload();
  };
  document.body.appendChild(button);
  if (lang !== 'en') return;
  document.documentElement.lang = 'en';
  document.documentElement.dir = 'ltr';
  translate(document.body);
  new MutationObserver((changes) => changes.forEach((c) => (c.type === 'characterData' ? translate(c.target) : c.addedNodes.forEach(translate))))
    .observe(document.body, { subtree: true, childList: true, characterData: true });
}
