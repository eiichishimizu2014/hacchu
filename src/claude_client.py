"""Claude API クライアント (anthropic SDK ラッパー).

* ``chat`` : 一般的な会話応答 (指標の解説など)
* ``parse_intent`` : ユーザー発話を構造化 JSON へ変換 (指標追加/削除/フィルタ変更等)
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from .config import ANTHROPIC_API_KEY, ANTHROPIC_MODEL

logger = logging.getLogger(__name__)

try:
    import anthropic
except Exception:  # pragma: no cover
    anthropic = None


SYSTEM_PROMPT_CHAT = """あなたは ETF 投資初心者を支援するアシスタントです。
- ユーザーの質問には日本語で簡潔に回答してください。
- 投資助言は避け, ファクト中心で, 最後に必ず「最終判断はご自身で」と添えてください。
- 指標の解説を求められた場合は, 数式・解釈・使い所を 3 行以内にまとめてください。
"""

SYSTEM_PROMPT_INTENT = """あなたは ETF スクリーニングアプリのコマンドパーサーです。
ユーザーの自然言語入力を解析し, 次の JSON フォーマット (1 オブジェクト) だけを返してください。
解説や前置きは一切不要で, JSON のみを返答します。

スキーマ:
{
  "action": "add_indicator" | "remove_indicator" | "set_filter" | "query" | "unknown",
  "indicator": {
    "key": "snake_case_identifier",     // action が add/remove の時のみ
    "display_name": "日本語の表示名",
    "description": "指標の意味",
    "source_field": "yfinance_info_key_or_null"
  },
  "filter": {
    "field": "expense_ratio"|"aum_usd"|"dividend_yield"|"return_1y"|"beta",
    "op": "<="|">="|"=="|"range",
    "value": <number or [min,max]>
  },
  "query": "そのまま会話として返したい文字列"
}

指標追加の source_field は, yfinance Ticker.info に存在するキー名が分かればそれ, 分からなければ null。
対応する既存指標 (key) の例: sharpe_ratio, max_drawdown, std_dev, dividend_growth, per, pbr, return_3y, return_5y, return_10y。

例:
入力: 「シャープレシオも表示して」
出力: {"action":"add_indicator","indicator":{"key":"sharpe_ratio","display_name":"シャープレシオ","description":"リスク調整後リターン","source_field":null}}

入力: 「配当成長率を非表示にして」
出力: {"action":"remove_indicator","indicator":{"key":"dividend_growth","display_name":"配当成長率","description":"","source_field":null}}

入力: 「経費率0.1%以下だけに絞って」
出力: {"action":"set_filter","filter":{"field":"expense_ratio","op":"<=","value":0.1}}

入力: 「VTI について教えて」
出力: {"action":"query","query":"VTI について教えて"}
"""


@dataclass
class IntentResult:
    action: str
    indicator: dict[str, Any] | None = None
    filter: dict[str, Any] | None = None
    query: str | None = None
    raw: str = ""


def _client():
    if anthropic is None:
        return None
    if not ANTHROPIC_API_KEY:
        return None
    try:
        return anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    except Exception as exc:
        logger.warning("Anthropic client init failed: %s", exc)
        return None


def chat(message: str, history: list[dict[str, str]] | None = None) -> str:
    """ユーザー向け通常チャット."""
    cli = _client()
    if cli is None:
        return _stub_chat(message)

    messages = []
    for h in history or []:
        messages.append({"role": h["role"], "content": h["content"]})
    messages.append({"role": "user", "content": message})

    try:
        resp = cli.messages.create(
            model=ANTHROPIC_MODEL,
            max_tokens=800,
            system=SYSTEM_PROMPT_CHAT,
            messages=messages,
        )
        return "".join(block.text for block in resp.content if getattr(block, "type", "") == "text")
    except Exception as exc:
        logger.exception("chat failed: %s", exc)
        return f"(Claude API でエラーが発生しました: {exc})"


def parse_intent(message: str) -> IntentResult:
    """ユーザー発話を構造化."""
    cli = _client()
    if cli is None:
        return _stub_parse(message)

    try:
        resp = cli.messages.create(
            model=ANTHROPIC_MODEL,
            max_tokens=500,
            system=SYSTEM_PROMPT_INTENT,
            messages=[{"role": "user", "content": message}],
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        return _parse_json(text, message)
    except Exception as exc:
        logger.exception("parse_intent failed: %s", exc)
        return IntentResult(action="unknown", query=message, raw=str(exc))


def _parse_json(text: str, original: str) -> IntentResult:
    text = text.strip()
    # ```json ... ``` でラップされている可能性をケア
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return IntentResult(action="unknown", query=original, raw=text)
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return IntentResult(action="unknown", query=original, raw=text)

    return IntentResult(
        action=data.get("action", "unknown"),
        indicator=data.get("indicator"),
        filter=data.get("filter"),
        query=data.get("query") or original,
        raw=text,
    )


# ---------------------------------------------------------------------------
# Stub implementations (API キー未設定時のフォールバック)
# ---------------------------------------------------------------------------
KEYWORD_TO_INDICATOR: dict[str, tuple[str, str]] = {
    "シャープ": ("sharpe_ratio", "シャープレシオ"),
    "ドローダウン": ("max_drawdown", "最大ドローダウン"),
    "標準偏差": ("std_dev", "標準偏差"),
    "ボラ": ("std_dev", "標準偏差"),
    "配当成長": ("dividend_growth", "配当成長率"),
    "PER": ("per", "PER"),
    "PBR": ("pbr", "PBR"),
    "3年リターン": ("return_3y", "3年リターン"),
    "5年リターン": ("return_5y", "5年リターン"),
    "10年リターン": ("return_10y", "10年リターン"),
    "乖離": ("benchmark_gap", "ベンチマーク乖離"),
}


def _stub_parse(message: str) -> IntentResult:
    lower = message.lower()
    # 指標検出
    for kw, (key, name) in KEYWORD_TO_INDICATOR.items():
        if kw.lower() in lower or kw in message:
            if any(x in message for x in ("非表示", "削除", "消して", "外して", "隠して")):
                return IntentResult(
                    action="remove_indicator",
                    indicator={"key": key, "display_name": name, "description": "", "source_field": None},
                    query=message,
                )
            if any(x in message for x in ("表示", "追加", "見せて", "出して")):
                return IntentResult(
                    action="add_indicator",
                    indicator={"key": key, "display_name": name, "description": "", "source_field": None},
                    query=message,
                )
    # フィルタ検出 (経費率/配当/リターン)
    m = re.search(r"経費率\s*([0-9\.]+)\s*%?\s*以下", message)
    if m:
        return IntentResult(
            action="set_filter",
            filter={"field": "expense_ratio", "op": "<=", "value": float(m.group(1))},
            query=message,
        )
    m = re.search(r"配当利回り\s*([0-9\.]+)\s*%?\s*以上", message)
    if m:
        return IntentResult(
            action="set_filter",
            filter={"field": "dividend_yield", "op": ">=", "value": float(m.group(1))},
            query=message,
        )
    return IntentResult(action="query", query=message)


def _stub_chat(message: str) -> str:
    return (
        "(Claude API キーが未設定のため, スタブ応答です) \n"
        "ご質問: " + message + "\n"
        "ANTHROPIC_API_KEY を .env に設定すると本物の応答になります。\n"
        "最終判断はご自身で。"
    )
