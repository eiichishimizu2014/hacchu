import {
  deleteIngredientByName,
  deleteOrderEntry,
  ensureIngredientByName,
  getGrid,
  normalizeIngredientName,
  upsertOrderQuantity,
} from './db.js';

const HELP = `このチャットでできること（例）:

【食材を追加】
・トマトを追加
・追加 きゅうり

【発注を記録】（日付省略で今日・東京）
・トマト 10
・トマト 10個 2026-04-20
・発注 たまねぎ 3
・にんじん 5 4/18

【発注セルを削除】
・トマト 2026-04-18 の発注を削除
・発注削除 トマト（日付省略で今日）

【食材を削除】（その食材の発注も消えます）
・トマトを削除
・食材削除 トマト

【一覧】
・一覧 / リスト

【ヘルプ】
・ヘルプ / ?`;

function nfkc(s) {
  return String(s || '')
    .trim()
    .normalize('NFKC')
    .replace(/\s+/g, ' ');
}

function extractDateToken(str, todayYmd, parseOptionalDate) {
  const t = nfkc(str);
  if (/今日|本日|きょう/i.test(t)) return todayYmd;
  const mIso = t.match(/\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b/);
  if (mIso) {
    const y = mIso[1];
    const mo = mIso[2].padStart(2, '0');
    const d = mIso[3].padStart(2, '0');
    return `${y}-${mo}-${d}`;
  }
  const mShort = t.match(/\b(\d{1,2})[/-](\d{1,2})\b/);
  if (mShort) {
    const y = todayYmd.slice(0, 4);
    const mo = mShort[1].padStart(2, '0');
    const d = mShort[2].padStart(2, '0');
    return `${y}-${mo}-${d}`;
  }
  try {
    return parseOptionalDate(t);
  } catch {
    return null;
  }
}

/**
 * @param {string} raw
 * @param {{ todayYmd: string, parseOptionalDate: (s: string) => string | null }} ctx
 */
export function handleChatMessage(raw, ctx) {
  let text = nfkc(raw);
  text = text.replace(/([\u4e00-\u9fff\u3041-\u3096\u30a1-\u30fa\u30fc])(\d)/g, '$1 $2');
  if (!text) {
    return { ok: false, reply: 'メッセージを入力してください。' };
  }

  if (/^(help|ヘルプ|\?|使い方)$/i.test(text)) {
    return { ok: true, reply: HELP, gridChanged: false };
  }

  if (/^(一覧|リスト|いちらん)$/i.test(text)) {
    const g = getGrid();
    if (!g.ingredients.length) {
      return { ok: true, reply: '食材がまだありません。', gridChanged: false };
    }
    const lines = g.ingredients.map((ing) => {
      const cells = g.cells[ing.id] || {};
      const parts = Object.keys(cells)
        .sort()
        .map((d) => `${d}:${cells[d]}`);
      return `・${ing.name} ${parts.length ? parts.join(', ') : '（発注なし）'}`;
    });
    return { ok: true, reply: lines.join('\n'), gridChanged: false };
  }

  // 発注セル削除: 「トマト 2026-04-18 の発注を削除」
  let m = text.match(
    /^(.+?)\s+(\d{4}-\d{1,2}-\d{1,2})\s*(?:の)?(?:発注|データ)?(?:を)?削除\s*$/
  );
  if (m) {
    const name = normalizeIngredientName(m[1]);
    const dm = nfkc(m[2]).match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
    if (!dm) {
      return { ok: false, reply: '日付は YYYY-MM-DD 形式で指定してください。' };
    }
    const normDate = `${dm[1]}-${dm[2].padStart(2, '0')}-${dm[3].padStart(2, '0')}`;
    try {
      const n = deleteOrderEntry(name, normDate);
      if (!n) return { ok: false, reply: `「${name}」の ${normDate} の発注は見つかりませんでした。` };
      return { ok: true, reply: `「${name}」の ${normDate} の発注を削除しました。`, gridChanged: true };
    } catch (e) {
      return { ok: false, reply: String(e.message || e) };
    }
  }

  // 発注削除 トマト [日付]
  m = text.match(/^発注削除\s+(.+?)(?:\s+(.+))?$/);
  if (m) {
    const name = normalizeIngredientName(m[1]);
    const dateRaw = m[2] ? nfkc(m[2]) : '';
    const dateYmd =
      !dateRaw || /今日|本日/i.test(dateRaw)
        ? ctx.todayYmd
        : extractDateToken(dateRaw, ctx.todayYmd, ctx.parseOptionalDate) ||
          (ctx.parseOptionalDate(dateRaw) ?? ctx.todayYmd);
    try {
      const n = deleteOrderEntry(name, dateYmd);
      if (!n) return { ok: false, reply: `「${name}」の ${dateYmd} の発注は見つかりませんでした。` };
      return { ok: true, reply: `「${name}」の ${dateYmd} の発注を削除しました。`, gridChanged: true };
    } catch (e) {
      return { ok: false, reply: String(e.message || e) };
    }
  }

  // 食材削除 トマト
  m = text.match(/^食材削除\s+(.+)$/);
  if (m) {
    const name = normalizeIngredientName(m[1]);
    try {
      const n = deleteIngredientByName(name);
      if (!n) return { ok: false, reply: `食材「${name}」は見つかりませんでした。` };
      return { ok: true, reply: `食材「${name}」を削除しました（関連する発注も削除済み）。`, gridChanged: true };
    } catch (e) {
      return { ok: false, reply: String(e.message || e) };
    }
  }

  // トマトを削除（食材）
  m = text.match(/^(.+?)を削除\s*$/);
  if (m) {
    const name = normalizeIngredientName(m[1]);
    if (!name) return { ok: false, reply: '食材名を指定してください。' };
    try {
      const n = deleteIngredientByName(name);
      if (!n) return { ok: false, reply: `食材「${name}」は見つかりませんでした。` };
      return { ok: true, reply: `食材「${name}」を削除しました。`, gridChanged: true };
    } catch (e) {
      return { ok: false, reply: String(e.message || e) };
    }
  }

  // 追加 トマト / トマトを追加
  m = text.match(/^追加\s+(.+)$/) || text.match(/^(.+?)を追加\s*$/);
  if (m) {
    const name = normalizeIngredientName(m[1]);
    if (!name) return { ok: false, reply: '食材名を指定してください。' };
    try {
      const row = ensureIngredientByName(name);
      return { ok: true, reply: `食材「${row.name}」を登録しました。`, gridChanged: true };
    } catch (e) {
      return { ok: false, reply: String(e.message || e) };
    }
  }

  // 発注 トマト 10 [日付]
  m = text.match(/^発注\s+(.+?)\s+(\d+)\s*(.*)$/);
  if (m) {
    const name = normalizeIngredientName(m[1]);
    const qty = m[2];
    const rest = nfkc(m[3] || '');
    let dateYmd = ctx.todayYmd;
    if (rest) {
      const d = extractDateToken(rest, ctx.todayYmd, ctx.parseOptionalDate);
      if (d) dateYmd = d;
      else {
        try {
          dateYmd = ctx.parseOptionalDate(rest) ?? ctx.todayYmd;
        } catch (e) {
          return { ok: false, reply: String(e.message || e) };
        }
      }
    }
    try {
      const r = upsertOrderQuantity(name, qty, dateYmd);
      return {
        ok: true,
        reply: `「${r.ingredient.name}」の ${r.date} の発注数を ${r.quantity} にしました。`,
        gridChanged: true,
      };
    } catch (e) {
      return { ok: false, reply: String(e.message || e) };
    }
  }

  // トマト 10個 ... / にんじん 5 2026-04-20
  m = text.match(
    /^(.+?)\s+(\d+)\s*(?:個|本|パック|枚|箱|袋|g|kg|キロ)?\s*(.*)$/
  );
  if (m) {
    const name = normalizeIngredientName(m[1]);
    if (!name || /^(追加|発注|削除|食材|一覧)$/i.test(name)) {
      return { ok: false, reply: 'よく分かりませんでした。「ヘルプ」で例を見てください。' };
    }
    const qty = m[2];
    const rest = nfkc(m[3] || '');
    let dateYmd = ctx.todayYmd;
    if (rest) {
      const d = extractDateToken(rest, ctx.todayYmd, ctx.parseOptionalDate);
      if (d) dateYmd = d;
      else {
        try {
          dateYmd = ctx.parseOptionalDate(rest) ?? ctx.todayYmd;
        } catch (e) {
          return { ok: false, reply: String(e.message || e) };
        }
      }
    }
    try {
      const r = upsertOrderQuantity(name, qty, dateYmd);
      return {
        ok: true,
        reply: `「${r.ingredient.name}」の ${r.date} の発注数を ${r.quantity} にしました。`,
        gridChanged: true,
      };
    } catch (e) {
      return { ok: false, reply: String(e.message || e) };
    }
  }

  return { ok: false, reply: 'よく分かりませんでした。「ヘルプ」と送ると例が表示されます。' };
}
