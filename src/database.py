"""SQLite スキーマ管理 + CRUD.

テーブル構成:
    etfs                 -- 銘柄マスター (ticker, name, category, description, region)
    etf_metrics          -- 指標スナップショット (日次追加)
    user_indicators      -- チャットで追加された動的指標の定義
    user_indicator_values -- 動的指標の値
    app_settings         -- アプリ全体の設定 (key/value)
"""
from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from .config import DB_PATH, ETF_LIST_CSV
from .data_fetcher import ETFMetrics

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS etfs (
    ticker      TEXT PRIMARY KEY,
    name        TEXT,
    category    TEXT,
    description TEXT,
    region      TEXT
);

CREATE TABLE IF NOT EXISTS etf_metrics (
    ticker          TEXT NOT NULL,
    fetched_at      TEXT NOT NULL,
    name            TEXT,
    currency        TEXT,
    price           REAL,
    expense_ratio   REAL,
    aum_usd         REAL,
    dividend_yield  REAL,
    return_1y       REAL,
    beta            REAL,
    per             REAL,
    pbr             REAL,
    return_3m       REAL,
    avg_per_5y      REAL,
    return_3y       REAL,
    return_5y       REAL,
    return_10y      REAL,
    std_dev         REAL,
    sharpe_ratio    REAL,
    max_drawdown    REAL,
    dividend_growth REAL,
    benchmark_gap   REAL,
    PRIMARY KEY (ticker, fetched_at)
);

CREATE INDEX IF NOT EXISTS idx_metrics_ticker ON etf_metrics(ticker);
CREATE INDEX IF NOT EXISTS idx_metrics_fetched ON etf_metrics(fetched_at);

-- チャットで動的に追加された指標のメタ情報
CREATE TABLE IF NOT EXISTS user_indicators (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       TEXT NOT NULL DEFAULT 'default',
    key           TEXT NOT NULL,
    display_name  TEXT NOT NULL,
    description   TEXT,
    formula       TEXT,
    visible       INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL,
    UNIQUE(user_id, key)
);

-- 動的指標の値
CREATE TABLE IF NOT EXISTS user_indicator_values (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL DEFAULT 'default',
    indicator   TEXT NOT NULL,
    ticker      TEXT NOT NULL,
    value       REAL,
    fetched_at  TEXT NOT NULL,
    UNIQUE(user_id, indicator, ticker)
);

CREATE TABLE IF NOT EXISTS app_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


# ---------------------------------------------------------------------------
# Connection helpers
# ---------------------------------------------------------------------------
@contextmanager
def get_conn(db_path: Path | str | None = None):
    path = str(db_path or DB_PATH)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None) -> None:
    """テーブル作成とシード (etfs のインポート)."""
    with get_conn(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        _seed_etfs_from_csv(conn)


def _seed_etfs_from_csv(conn: sqlite3.Connection) -> None:
    if not ETF_LIST_CSV.exists():
        logger.warning("ETF CSV が見つかりません: %s", ETF_LIST_CSV)
        return
    df = pd.read_csv(ETF_LIST_CSV)
    rows = df.to_dict(orient="records")
    cur = conn.cursor()
    cur.executemany(
        """
        INSERT OR REPLACE INTO etfs (ticker, name, category, description, region)
        VALUES (:ticker, :name, :category, :description, :region)
        """,
        rows,
    )
    logger.info("etfs テーブルに %d 件シード", len(rows))


# ---------------------------------------------------------------------------
# ETF master
# ---------------------------------------------------------------------------
def list_etfs(category: str | None = None) -> pd.DataFrame:
    with get_conn() as conn:
        if category and category != "all":
            df = pd.read_sql(
                "SELECT * FROM etfs WHERE category = ? ORDER BY ticker",
                conn,
                params=(category,),
            )
        else:
            df = pd.read_sql("SELECT * FROM etfs ORDER BY ticker", conn)
    return df


def get_etf(ticker: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM etfs WHERE ticker = ?", (ticker,)).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Metrics snapshots
# ---------------------------------------------------------------------------
def insert_metrics(metrics: ETFMetrics | Iterable[ETFMetrics]) -> int:
    if isinstance(metrics, ETFMetrics):
        metrics = [metrics]
    rows = [m.to_dict() for m in metrics if m is not None]
    if not rows:
        return 0
    with get_conn() as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO etf_metrics (
                ticker, fetched_at, name, currency, price,
                expense_ratio, aum_usd, dividend_yield, return_1y, beta,
                per, pbr, return_3m, avg_per_5y,
                return_3y, return_5y, return_10y, std_dev, sharpe_ratio,
                max_drawdown, dividend_growth, benchmark_gap
            ) VALUES (
                :ticker, :fetched_at, :name, :currency, :price,
                :expense_ratio, :aum_usd, :dividend_yield, :return_1y, :beta,
                :per, :pbr, :return_3m, :avg_per_5y,
                :return_3y, :return_5y, :return_10y, :std_dev, :sharpe_ratio,
                :max_drawdown, :dividend_growth, :benchmark_gap
            )
            """,
            rows,
        )
    return len(rows)


def latest_metrics_df() -> pd.DataFrame:
    """各 ETF の最新メトリクスをまとめて取得."""
    query = """
    SELECT m.*
    FROM etf_metrics m
    INNER JOIN (
        SELECT ticker, MAX(fetched_at) AS mx
        FROM etf_metrics
        GROUP BY ticker
    ) last ON m.ticker = last.ticker AND m.fetched_at = last.mx
    """
    with get_conn() as conn:
        df = pd.read_sql(query, conn)
    return df


def metrics_for_ticker(ticker: str) -> pd.DataFrame:
    with get_conn() as conn:
        return pd.read_sql(
            "SELECT * FROM etf_metrics WHERE ticker = ? ORDER BY fetched_at",
            conn,
            params=(ticker,),
        )


# ---------------------------------------------------------------------------
# User-defined indicators (動的な指標追加/削除)
# ---------------------------------------------------------------------------
def add_user_indicator(
    key: str,
    display_name: str,
    description: str = "",
    formula: str = "",
    user_id: str = "default",
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO user_indicators
                (user_id, key, display_name, description, formula, visible, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            (user_id, key, display_name, description, formula, datetime.utcnow().isoformat()),
        )


def set_indicator_visibility(key: str, visible: bool, user_id: str = "default") -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE user_indicators SET visible = ? WHERE user_id = ? AND key = ?",
            (1 if visible else 0, user_id, key),
        )


def list_user_indicators(user_id: str = "default", only_visible: bool = False) -> pd.DataFrame:
    query = "SELECT * FROM user_indicators WHERE user_id = ?"
    if only_visible:
        query += " AND visible = 1"
    query += " ORDER BY created_at"
    with get_conn() as conn:
        return pd.read_sql(query, conn, params=(user_id,))


def save_indicator_value(
    indicator: str,
    ticker: str,
    value: float | None,
    user_id: str = "default",
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO user_indicator_values
                (user_id, indicator, ticker, value, fetched_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, indicator, ticker, value, datetime.utcnow().isoformat()),
        )


def load_indicator_values(indicator: str, user_id: str = "default") -> pd.DataFrame:
    with get_conn() as conn:
        return pd.read_sql(
            "SELECT ticker, value FROM user_indicator_values WHERE user_id = ? AND indicator = ?",
            conn,
            params=(user_id, indicator),
        )


def delete_user_indicator(key: str, user_id: str = "default") -> None:
    with get_conn() as conn:
        conn.execute(
            "DELETE FROM user_indicators WHERE user_id = ? AND key = ?", (user_id, key)
        )
        conn.execute(
            "DELETE FROM user_indicator_values WHERE user_id = ? AND indicator = ?",
            (user_id, key),
        )


# ---------------------------------------------------------------------------
# App settings (key/value)
# ---------------------------------------------------------------------------
def get_setting(key: str, default: Any = None) -> Any:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return default
    try:
        return json.loads(row["value"])
    except json.JSONDecodeError:
        return row["value"]


def set_setting(key: str, value: Any) -> None:
    payload = json.dumps(value, ensure_ascii=False)
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (key, payload)
        )
