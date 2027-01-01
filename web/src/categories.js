// Mirrors app/services/categories.py: what the pages show for each kind of item.
export const CATEGORIES = { laptop: '💻 لپ‌تاپ', phone: '📱 گوشی', tablet: '📲 تبلت', watch: '⌚ ساعت', accessory: '🎧 لوازم جانبی' };
export const categoryOf = (fields) => fields.category || 'laptop';

const LABELS = { ram: 'رم', storage: 'حافظه', color: 'رنگ', battery: 'سلامت باتری', registry: 'رجیستری', network: 'نوع اتصال', size: 'سایز', kind: 'نوع کالا', compatible: 'سازگار با' };
const EXTRA = { laptop: ['ram', 'storage'], phone: ['storage', 'color', 'battery', 'registry'], tablet: ['storage', 'color', 'network'], watch: ['size', 'color', 'battery'], accessory: ['kind', 'compatible'] };

export const specList = (fields) => (EXTRA[categoryOf(fields)] || []).map((key) => [LABELS[key], fields[key]]);
