import { DatabaseSync } from 'node:sqlite';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
// Render 等: 永続ディスクのマウント先を DATA_DIR（例: /data）に指定
const dataDir = process.env.DATA_DIR
  ? process.env.DATA_DIR
  : path.join(__dirname, '..', 'data');
const dbPath = path.join(dataDir, 'master.db');

fs.mkdirSync(dataDir, { recursive: true });

const db = new DatabaseSync(dbPath);
db.exec(`PRAGMA foreign_keys = ON`);

db.exec(`
  CREATE TABLE IF NOT EXISTS ingredients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    created_at TEXT DEFAULT (datetime('now'))
  );

  CREATE TABLE IF NOT EXISTS order_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ingredient_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity >= 0),
    UNIQUE(ingredient_id, date),
    FOREIGN KEY (ingredient_id) REFERENCES ingredients(id) ON DELETE CASCADE
  );

  CREATE INDEX IF NOT EXISTS idx_order_entries_date ON order_entries(date);
`);

export function normalizeIngredientName(name) {
  return String(name || '').trim();
}

export function ensureIngredientByName(name) {
  const n = normalizeIngredientName(name);
  if (!n) throw new Error('食材名が空です');

  const find = db.prepare(`SELECT id, name FROM ingredients WHERE name = ? COLLATE NOCASE`);
  const existing = find.get(n);
  if (existing) return existing;

  db.prepare(`INSERT INTO ingredients (name) VALUES (?)`).run(n);
  return find.get(n);
}

export function upsertOrderQuantity(ingredientName, quantity, dateYmd) {
  const qty = Number(quantity);
  if (!Number.isFinite(qty) || qty < 0) throw new Error('発注数が不正です');

  const ing = ensureIngredientByName(ingredientName);
  const stmt = db.prepare(`
    INSERT INTO order_entries (ingredient_id, date, quantity)
    VALUES (?, ?, ?)
    ON CONFLICT(ingredient_id, date) DO UPDATE SET quantity = excluded.quantity
  `);
  stmt.run(ing.id, dateYmd, Math.floor(qty));
  return { ingredient: ing, date: dateYmd, quantity: Math.floor(qty) };
}

export function getGrid() {
  const ingredients = db.prepare(`SELECT id, name FROM ingredients ORDER BY name COLLATE NOCASE`).all();

  const dates = db
    .prepare(`SELECT DISTINCT date FROM order_entries ORDER BY date`)
    .all()
    .map((r) => r.date);

  const entries = db.prepare(`SELECT ingredient_id, date, quantity FROM order_entries`).all();
  const cells = {};
  for (const e of entries) {
    if (!cells[e.ingredient_id]) cells[e.ingredient_id] = {};
    cells[e.ingredient_id][e.date] = e.quantity;
  }

  return { ingredients, dates, cells };
}

/** @returns {number} 削除した行数 */
export function deleteIngredientByName(name) {
  const n = normalizeIngredientName(name);
  if (!n) throw new Error('食材名が空です');
  return Number(db.prepare(`DELETE FROM ingredients WHERE name = ? COLLATE NOCASE`).run(n).changes ?? 0);
}

/** @returns {number} 削除した行数 */
export function deleteOrderEntry(ingredientName, dateYmd) {
  const n = normalizeIngredientName(ingredientName);
  if (!n) throw new Error('食材名が空です');
  const ing = db.prepare(`SELECT id FROM ingredients WHERE name = ? COLLATE NOCASE`).get(n);
  if (!ing) return 0;
  return Number(
    db.prepare(`DELETE FROM order_entries WHERE ingredient_id = ? AND date = ?`).run(ing.id, dateYmd).changes ?? 0
  );
}

export { db };
