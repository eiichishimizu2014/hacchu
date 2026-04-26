"""Global configuration helpers.

Loads environment variables from .env when running locally, exposes the
paths and Claude API settings used across the app.
"""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:  # pragma: no cover - dotenv is optional in production
    pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = Path(os.getenv("DB_PATH", str(DATA_DIR / "etf_data.db")))
ETF_LIST_CSV = DATA_DIR / "etf_list.csv"

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5")

# カテゴリ定義 (内部コード -> 表示名)
CATEGORIES: dict[str, str] = {
    "us_broad": "米国全体",
    "jp_broad": "日本全体",
    "tech": "テクノロジー",
    "healthcare": "ヘルスケア",
    "finance": "金融",
    "high_dividend": "高配当",
    "emerging": "新興国",
    "bond": "債券",
}

# スライダーのデフォルト値 (仕様書 3.1)
DEFAULT_SLIDER_VALUES = {
    "expense_ratio_max": 1.0,       # %
    "aum_min_usd": 0.0,             # USD
    "dividend_yield_range": (0.0, 10.0),   # %
    "return_1y_range": (-30.0, 50.0),      # %
    "beta_range": (0.0, 2.0),
}

# 詳細指標の初期非表示リスト (仕様書 3.2)
DETAILED_METRICS = [
    "return_3y",
    "return_5y",
    "return_10y",
    "std_dev",
    "sharpe_ratio",
    "max_drawdown",
    "per",
    "pbr",
    "dividend_growth",
    "benchmark_gap",
]
