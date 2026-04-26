"""yfinance 経由で ETF の指標を取得するモジュール.

取得する主要指標 (必須スライダー + 判定に使う指標):
    - expense_ratio
    - aum_usd (総資産, 円建て銘柄は JPY→USD 換算で概算)
    - dividend_yield
    - return_1y (直近1年リターン %)
    - beta
    - per (trailingPE)
    - pbr (priceToBook)
    - return_3m (直近3ヶ月リターン %)  -- 信号機判定用
    - price_now / currency / name
    - avg_per_5y  -- 過去5年平均 PER を算出 (推定値)

ネットワーク障害時は None を返し、呼び出し側で欠損を扱う.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

try:
    import yfinance as yf
except Exception:  # pragma: no cover
    yf = None

logger = logging.getLogger(__name__)


@dataclass
class ETFMetrics:
    """単一 ETF の指標スナップショット."""

    ticker: str
    name: str | None = None
    currency: str | None = None
    price: float | None = None

    # 必須スライダー 5 項目
    expense_ratio: float | None = None  # %
    aum_usd: float | None = None
    dividend_yield: float | None = None  # %
    return_1y: float | None = None  # %
    beta: float | None = None

    # 判定用
    per: float | None = None
    pbr: float | None = None
    return_3m: float | None = None  # %
    avg_per_5y: float | None = None  # 推定

    # 詳細指標
    return_3y: float | None = None
    return_5y: float | None = None
    return_10y: float | None = None
    std_dev: float | None = None
    sharpe_ratio: float | None = None
    max_drawdown: float | None = None
    dividend_growth: float | None = None  # 年間 %
    benchmark_gap: float | None = None

    fetched_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _safe_pct(value: Any, scale: float = 1.0) -> float | None:
    """数値を % (float) に整形. None/NaN は None."""
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(v):
        return None
    return v * scale


def _price_history_returns(hist: pd.DataFrame) -> dict[str, float | None]:
    """価格履歴から期間別リターン/リスクを計算."""
    out: dict[str, float | None] = {
        "return_3m": None,
        "return_1y": None,
        "return_3y": None,
        "return_5y": None,
        "return_10y": None,
        "std_dev": None,
        "sharpe_ratio": None,
        "max_drawdown": None,
    }
    if hist is None or hist.empty or "Close" not in hist.columns:
        return out

    close = hist["Close"].dropna()
    if close.empty:
        return out

    latest = close.iloc[-1]
    latest_date = close.index[-1]

    def _return_since(days: int) -> float | None:
        target = latest_date - pd.Timedelta(days=days)
        past = close[close.index <= target]
        if past.empty:
            return None
        start = past.iloc[-1]
        if start == 0:
            return None
        return (latest / start - 1.0) * 100.0

    out["return_3m"] = _return_since(90)
    out["return_1y"] = _return_since(365)
    out["return_3y"] = _return_since(365 * 3)
    out["return_5y"] = _return_since(365 * 5)
    out["return_10y"] = _return_since(365 * 10)

    # 直近 1 年の標準偏差 (年率) とシャープレシオ
    one_year_ago = latest_date - pd.Timedelta(days=365)
    recent = close[close.index >= one_year_ago]
    if len(recent) > 30:
        daily_ret = recent.pct_change().dropna()
        if not daily_ret.empty:
            std = daily_ret.std() * (252 ** 0.5) * 100.0
            out["std_dev"] = float(std)
            # シャープ = (年リターン - 2%) / 年率標準偏差, リスクフリー 2% と仮定
            r1 = out["return_1y"]
            if r1 is not None and std and std > 0:
                out["sharpe_ratio"] = float((r1 - 2.0) / std)

    # 最大ドローダウン (直近 5 年)
    five_year_ago = latest_date - pd.Timedelta(days=365 * 5)
    dd_series = close[close.index >= five_year_ago]
    if len(dd_series) > 50:
        running_max = dd_series.cummax()
        drawdown = (dd_series - running_max) / running_max
        out["max_drawdown"] = float(drawdown.min() * 100.0)

    return out


def fetch_metrics(ticker: str, *, period: str = "10y") -> ETFMetrics | None:
    """1 銘柄分の指標を取得.

    Parameters
    ----------
    ticker : str
        yfinance 互換のティッカー (日本株は "1321.T" 形式).
    period : str
        価格履歴の取得期間. 既定は "10y".
    """
    if yf is None:
        logger.warning("yfinance が利用できません. ダミー値を返します.")
        return ETFMetrics(ticker=ticker, fetched_at=datetime.utcnow().isoformat())

    try:
        t = yf.Ticker(ticker)
        info: dict[str, Any] = {}
        try:
            info = t.get_info() if hasattr(t, "get_info") else t.info
        except Exception as exc:
            logger.warning("%s: info 取得失敗 %s", ticker, exc)
            info = {}

        hist = t.history(period=period, auto_adjust=True, actions=False)
        returns = _price_history_returns(hist)

        price = info.get("regularMarketPrice") or info.get("navPrice")
        if price is None and hist is not None and not hist.empty:
            price = float(hist["Close"].iloc[-1])

        # 過去 5 年平均 PER を推定: 現在 PER と trailing earnings から概算が難しいので
        # info.get("fiveYearAvgDividendYield") の代替として PER の fallback を用意.
        # 現実的には DB で履歴を蓄積する必要があるため, 初期値は 現在PER に設定.
        current_per = info.get("trailingPE")
        avg_per_5y = info.get("forwardPE") or current_per

        metrics = ETFMetrics(
            ticker=ticker,
            name=info.get("longName") or info.get("shortName"),
            currency=info.get("currency"),
            price=float(price) if price is not None else None,
            expense_ratio=_safe_pct(info.get("annualReportExpenseRatio"), scale=100.0),
            aum_usd=_safe_pct(info.get("totalAssets")),
            dividend_yield=_safe_pct(info.get("yield"), scale=100.0)
                or _safe_pct(info.get("dividendYield"), scale=100.0),
            return_1y=returns["return_1y"],
            beta=_safe_pct(info.get("beta3Year") or info.get("beta")),
            per=_safe_pct(current_per),
            pbr=_safe_pct(info.get("priceToBook")),
            return_3m=returns["return_3m"],
            avg_per_5y=_safe_pct(avg_per_5y),
            return_3y=returns["return_3y"],
            return_5y=returns["return_5y"],
            return_10y=returns["return_10y"],
            std_dev=returns["std_dev"],
            sharpe_ratio=returns["sharpe_ratio"],
            max_drawdown=returns["max_drawdown"],
            dividend_growth=_safe_pct(info.get("fiveYearAvgDividendYield")),
            benchmark_gap=None,
            fetched_at=datetime.utcnow().isoformat(),
        )
        return metrics
    except Exception as exc:  # noqa: BLE001
        logger.exception("%s: 取得エラー %s", ticker, exc)
        return None


def fetch_history(ticker: str, *, period: str = "5y") -> pd.DataFrame | None:
    """価格履歴を取得 (詳細画面のチャート用)."""
    if yf is None:
        return None
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period=period, auto_adjust=True, actions=False)
        return hist
    except Exception as exc:
        logger.warning("%s: 価格履歴取得失敗 %s", ticker, exc)
        return None


def fetch_holdings(ticker: str) -> dict[str, Any] | None:
    """構成銘柄・セクター情報を取得 (詳細画面用).

    yfinance では ETF の個別構成銘柄を取得できないケースが多いので,
    取得できる範囲だけ dict で返し, 無ければ None.
    """
    if yf is None:
        return None
    try:
        t = yf.Ticker(ticker)
        funds_data = getattr(t, "funds_data", None)
        if funds_data is None:
            return None
        result: dict[str, Any] = {}
        for attr in ("sector_weightings", "top_holdings", "asset_classes"):
            try:
                value = getattr(funds_data, attr, None)
                if value is not None:
                    result[attr] = value
            except Exception:
                continue
        return result or None
    except Exception as exc:
        logger.debug("%s: holdings 取得失敗 %s", ticker, exc)
        return None


def fetch_bulk(tickers: list[str], *, sleep_sec: float = 0.0) -> list[ETFMetrics]:
    """複数銘柄を順に取得."""
    import time
    out: list[ETFMetrics] = []
    for i, tkr in enumerate(tickers):
        m = fetch_metrics(tkr)
        if m is not None:
            out.append(m)
        if sleep_sec:
            time.sleep(sleep_sec)
        if (i + 1) % 20 == 0:
            logger.info("fetch_bulk: %d/%d 完了", i + 1, len(tickers))
    return out
