"""自然言語で追加された指標の取得・保存を司る.

基本フロー:
    1. ``parse_intent`` の結果として `add_indicator` が来る
    2. ``add_and_populate`` が呼ばれ, DB に定義を保存し,
       yfinance から値を取り回して ``user_indicator_values`` に格納
    3. 画面側は ``list_user_indicators(only_visible=True)`` を読み出して
       追加列として表示
"""
from __future__ import annotations

import logging
from typing import Any

import pandas as pd

from . import database as db
from . import data_fetcher as df

logger = logging.getLogger(__name__)


# 既知のキー -> 取得方法
SUPPORTED_KEYS: dict[str, dict[str, Any]] = {
    "sharpe_ratio": {"display_name": "シャープレシオ", "from_metrics": "sharpe_ratio"},
    "max_drawdown": {"display_name": "最大ドローダウン(%)", "from_metrics": "max_drawdown"},
    "std_dev": {"display_name": "標準偏差(年率%)", "from_metrics": "std_dev"},
    "dividend_growth": {"display_name": "配当成長率(5y 平均%)", "from_metrics": "dividend_growth"},
    "per": {"display_name": "PER", "from_metrics": "per"},
    "pbr": {"display_name": "PBR", "from_metrics": "pbr"},
    "return_3y": {"display_name": "3年リターン(%)", "from_metrics": "return_3y"},
    "return_5y": {"display_name": "5年リターン(%)", "from_metrics": "return_5y"},
    "return_10y": {"display_name": "10年リターン(%)", "from_metrics": "return_10y"},
    "benchmark_gap": {"display_name": "ベンチマーク乖離(%)", "from_metrics": "benchmark_gap"},
}


def add_and_populate(
    key: str,
    display_name: str,
    description: str = "",
    tickers: list[str] | None = None,
    user_id: str = "default",
) -> tuple[bool, str]:
    """指標を登録し, 可能なら値をバックフィルする.

    戻り値: (成功フラグ, ユーザー向けメッセージ)
    """
    key = key.strip().lower()
    cfg = SUPPORTED_KEYS.get(key)

    # 既存メトリクスに存在する場合は DB の最新メトリクスから値をコピー
    if cfg is not None:
        db.add_user_indicator(
            key=key,
            display_name=cfg["display_name"],
            description=description or cfg.get("description", ""),
            formula=cfg["from_metrics"],
            user_id=user_id,
        )
        latest = db.latest_metrics_df()
        src = cfg["from_metrics"]
        if src in latest.columns:
            for _, row in latest.iterrows():
                db.save_indicator_value(
                    indicator=key,
                    ticker=row["ticker"],
                    value=None if pd.isna(row[src]) else float(row[src]),
                    user_id=user_id,
                )
        return True, f"指標 “{cfg['display_name']}” を追加しました。"

    # 未知のキー → 定義だけ登録し, yfinance info キーとして取得を試す
    db.add_user_indicator(
        key=key,
        display_name=display_name or key,
        description=description,
        formula=f"info:{key}",
        user_id=user_id,
    )

    if tickers is None:
        etfs = db.list_etfs()
        tickers = etfs["ticker"].tolist()

    filled = 0
    for t in tickers:
        value = _fetch_info_field(t, key)
        db.save_indicator_value(indicator=key, ticker=t, value=value, user_id=user_id)
        if value is not None:
            filled += 1
    return True, (
        f"カスタム指標 “{display_name or key}” を追加しました "
        f"({filled}/{len(tickers)} 件でデータ取得)."
    )


def _fetch_info_field(ticker: str, field: str) -> float | None:
    try:
        import yfinance as yf
    except Exception:
        return None
    try:
        t = yf.Ticker(ticker)
        info = t.get_info() if hasattr(t, "get_info") else t.info
        val = info.get(field)
        if val is None:
            return None
        return float(val)
    except Exception:
        return None


def remove_indicator(key: str, user_id: str = "default") -> tuple[bool, str]:
    df_ind = db.list_user_indicators(user_id=user_id)
    if key not in df_ind["key"].tolist():
        return False, f"指標 “{key}” は登録されていません。"
    db.set_indicator_visibility(key, False, user_id=user_id)
    return True, f"指標 “{key}” を非表示にしました。(完全削除するにはDBからdelete)"


def visible_indicators_df(user_id: str = "default") -> pd.DataFrame:
    return db.list_user_indicators(user_id=user_id, only_visible=True)


def merge_into_metrics(metrics_df: pd.DataFrame, user_id: str = "default") -> pd.DataFrame:
    """メトリクス DataFrame にユーザー追加指標を横付けして返す."""
    vis = visible_indicators_df(user_id=user_id)
    if vis.empty:
        return metrics_df
    out = metrics_df.copy()
    for _, ind in vis.iterrows():
        key = ind["key"]
        values = db.load_indicator_values(indicator=key, user_id=user_id)
        if values.empty:
            # もし既存メトリクス列ならそのまま使う
            if key in out.columns:
                continue
            out[key] = None
            continue
        series = values.set_index("ticker")["value"]
        out[key] = out["ticker"].map(series)
    return out
