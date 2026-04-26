import { useCallback, useEffect, useMemo, useState } from 'react';
import { ChatPanel } from './ChatPanel';
import { apiUrl } from './api';

type Ingredient = { id: number; name: string };
type Grid = {
  ingredients: Ingredient[];
  dates: string[];
  cells: Record<number, Record<string, number>>;
};

function todayTokyoYmd(): string {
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

async function fetchGrid(): Promise<Grid> {
  const r = await fetch(apiUrl('/api/grid'));
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export function App() {
  const [grid, setGrid] = useState<Grid | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const today = useMemo(() => todayTokyoYmd(), []);

  const load = useCallback(async () => {
    setError(null);
    setLoading(true);
    try {
      const g = await fetchGrid();
      setGrid(g);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const allDates = useMemo(() => {
    if (!grid) return [];
    const set = new Set(grid.dates);
    for (const row of grid.ingredients) {
      const c = grid.cells[row.id];
      if (c) Object.keys(c).forEach((d) => set.add(d));
    }
    return Array.from(set).sort();
  }, [grid]);

  return (
    <div className="app">
      <div className="app-layout">
        <div className="app-main">
          <header className="top">
            <div>
              <h1>発注管理</h1>
              <p className="sub">
                行が食材、列が日付です。右のチャットから追加・発注・削除ができます。
              </p>
            </div>
            <div className="toolbar">
              <button type="button" className="secondary" onClick={() => void load()}>
                表を再読み込み
              </button>
            </div>
          </header>

          {error ? <div className="banner error">{error}</div> : null}

          <div className="table-wrap">
            {loading && !grid ? (
              <p style={{ padding: '1.25rem' }}>読み込み中…</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>食材</th>
                    {allDates.length === 0 ? (
                      <th className="muted">日付列は発注を記録すると表示されます</th>
                    ) : (
                      allDates.map((d) => (
                        <th key={d} className={d === today ? 'today' : undefined}>
                          {d}
                        </th>
                      ))
                    )}
                  </tr>
                </thead>
                <tbody>
                  {!grid || grid.ingredients.length === 0 ? (
                    <tr>
                      <td colSpan={Math.max(allDates.length, 1) + 1} className="muted">
                        食材がありません。チャットで「トマトを追加」などと入力してください。
                      </td>
                    </tr>
                  ) : (
                    grid.ingredients.map((ing) => (
                      <tr key={ing.id}>
                        <td>{ing.name}</td>
                        {allDates.length === 0 ? (
                          <td className="muted">—</td>
                        ) : (
                          allDates.map((d) => {
                            const q = grid.cells[ing.id]?.[d];
                            return (
                              <td
                                key={d}
                                className={d === today ? 'today' : undefined}
                              >
                                {q != null ? q : <span className="muted">—</span>}
                              </td>
                            );
                          })
                        )}
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            )}
          </div>
        </div>

        <ChatPanel onGridMaybeChanged={() => void load()} />
      </div>
    </div>
  );
}
