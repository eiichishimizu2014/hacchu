import express from 'express';
import cors from 'cors';
import path from 'path';
import { fileURLToPath } from 'url';
import { handleChatMessage } from './chat.js';
import {
  deleteIngredientByName,
  deleteOrderEntry,
  ensureIngredientByName,
  getGrid,
  normalizeIngredientName,
  upsertOrderQuantity,
} from './db.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(__dirname, '..');

function todayTokyoYmd() {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Tokyo',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date());
  const y = parts.find((p) => p.type === 'year')?.value;
  const m = parts.find((p) => p.type === 'month')?.value;
  const d = parts.find((p) => p.type === 'day')?.value;
  return `${y}-${m}-${d}`;
}

function parseOptionalDate(input) {
  if (input == null || String(input).trim() === '') return null;
  const s = String(input).trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
  const t = Date.parse(s);
  if (Number.isNaN(t)) throw new Error('日付の形式が不正です（YYYY-MM-DD など）');
  const u = new Date(t);
  const y = u.getUTCFullYear();
  const m = String(u.getUTCMonth() + 1).padStart(2, '0');
  const d = String(u.getUTCDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

const app = express();
app.set('trust proxy', 1);
const allowedOrigins = String(process.env.CORS_ORIGINS || '')
  .split(',')
  .map((v) => v.trim())
  .filter(Boolean);
app.use(
  cors({
    origin(origin, callback) {
      // ブラウザ以外のクライアント（curl / ネイティブアプリなど）は origin が空の場合がある
      if (!origin) return callback(null, true);
      if (allowedOrigins.length === 0) return callback(null, true);
      if (allowedOrigins.includes(origin)) return callback(null, true);
      return callback(new Error('CORS blocked'));
    },
  })
);
app.use(express.json());

app.get('/api/health', (_req, res) => {
  res.json({ ok: true, today: todayTokyoYmd() });
});

app.get('/api/grid', (_req, res) => {
  try {
    res.json(getGrid());
  } catch (e) {
    res.status(500).json({ error: String(e.message || e) });
  }
});

app.post('/api/ingredients', (req, res) => {
  try {
    const name = normalizeIngredientName(req.body?.name);
    if (!name) return res.status(400).json({ error: 'name が必要です' });
    const row = ensureIngredientByName(name);
    res.json(row);
  } catch (e) {
    res.status(400).json({ error: String(e.message || e) });
  }
});

app.post('/api/orders', (req, res) => {
  try {
    const ingredientName = req.body?.ingredientName ?? req.body?.name;
    const quantity = req.body?.quantity ?? req.body?.発注数;
    const dateRaw = req.body?.date ?? req.body?.日付;

    const dateYmd = parseOptionalDate(dateRaw) ?? todayTokyoYmd();
    const result = upsertOrderQuantity(ingredientName, quantity, dateYmd);
    res.json(result);
  } catch (e) {
    res.status(400).json({ error: String(e.message || e) });
  }
});

app.post('/api/chat', (req, res) => {
  try {
    const message = req.body?.message ?? req.body?.text ?? '';
    const result = handleChatMessage(message, {
      todayYmd: todayTokyoYmd(),
      parseOptionalDate,
    });
    const status = result.ok ? 200 : 400;
    res.status(status).json(result);
  } catch (e) {
    res.status(500).json({ ok: false, reply: String(e.message || e) });
  }
});

app.delete('/api/ingredients', (req, res) => {
  try {
    const name = normalizeIngredientName(req.query?.name ?? req.body?.name);
    if (!name) return res.status(400).json({ error: 'name が必要です' });
    const n = deleteIngredientByName(name);
    if (!n) return res.status(404).json({ error: '食材が見つかりません' });
    res.json({ deleted: n });
  } catch (e) {
    res.status(400).json({ error: String(e.message || e) });
  }
});

app.delete('/api/orders', (req, res) => {
  try {
    const ingredientName = req.body?.ingredientName ?? req.body?.name;
    const dateRaw = req.body?.date ?? req.body?.日付;
    if (!dateRaw) return res.status(400).json({ error: 'date が必要です' });
    const dateYmd = parseOptionalDate(dateRaw);
    if (!dateYmd) return res.status(400).json({ error: '日付が不正です' });
    const n = deleteOrderEntry(ingredientName, dateYmd);
    if (!n) return res.status(404).json({ error: '発注が見つかりません' });
    res.json({ deleted: n });
  } catch (e) {
    res.status(400).json({ error: String(e.message || e) });
  }
});

const clientDist = path.join(root, 'client', 'dist');
const isProd = process.env.NODE_ENV === 'production';

if (isProd) {
  app.use(express.static(clientDist));
  app.get('*', (_req, res) => {
    res.sendFile(path.join(clientDist, 'index.html'));
  });
}

const PORT = Number(process.env.PORT) || 8787;
app.listen(PORT, () => {
  console.log(`発注API http://localhost:${PORT}`);
  if (!isProd) console.log('開発時: Vite は npm run dev で起動（プロキシ経由で API に接続）');
});
