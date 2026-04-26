"""信号機判定ロジック.

仕様書 3.3 に従い, 緑 / 黄 / 赤 の 3 色で判定する.

* 緑 (BUY):  PER が 過去5年平均より 10% 以上低い
           かつ 経費率が 0.2% 以下
           かつ 直近 3ヶ月で 5% 以上下落
* 赤 (WAIT): PER が 過去5年平均より 10% 以上高い
           かつ 直近 1 年で 30% 以上上昇
* 黄 (NEUTRAL): 上記以外
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

Signal = Literal["green", "yellow", "red"]


@dataclass
class SignalResult:
    signal: Signal
    emoji: str
    label: str
    reasons: list[str]

    @property
    def reason_text(self) -> str:
        return " / ".join(self.reasons)


def _fmt_pct(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "N/A"
    return f"{value:.{digits}f}%"


def judge(metrics: dict[str, Any]) -> SignalResult:
    """指標辞書から信号を判定.

    metrics には ETFMetrics.to_dict() もしくは DB の 1 行を想定.
    欠損は判定に使わず, 判定できない条件はスキップする.
    """
    per = metrics.get("per")
    avg_per = metrics.get("avg_per_5y")
    expense = metrics.get("expense_ratio")
    r3m = metrics.get("return_3m")
    r1y = metrics.get("return_1y")

    reasons: list[str] = []

    # PER 乖離 (過去 5 年平均比)
    per_gap: float | None = None
    if per is not None and avg_per is not None and avg_per > 0:
        per_gap = (per / avg_per - 1.0) * 100.0

    # --- 緑判定 -----------------------------------------------------------
    green_ok = True
    green_reason: list[str] = []
    if per_gap is not None:
        if per_gap <= -10.0:
            green_reason.append(f"PER が過去平均より{abs(per_gap):.1f}%割安")
        else:
            green_ok = False
    else:
        green_ok = False

    if expense is not None:
        if expense <= 0.2:
            green_reason.append(f"経費率が{_fmt_pct(expense, 2)}と低水準")
        else:
            green_ok = False
    else:
        # 経費率が取得できない場合は強気判定を出さない
        green_ok = False

    if r3m is not None:
        if r3m <= -5.0:
            green_reason.append(f"直近3ヶ月で{_fmt_pct(r3m)}下落")
        else:
            green_ok = False
    else:
        green_ok = False

    if green_ok:
        return SignalResult(
            signal="green",
            emoji="🟢",
            label="割安・買い時の可能性",
            reasons=green_reason,
        )

    # --- 赤判定 -----------------------------------------------------------
    red_ok = True
    red_reason: list[str] = []
    if per_gap is not None:
        if per_gap >= 10.0:
            red_reason.append(f"PER が過去平均より{per_gap:.1f}%割高")
        else:
            red_ok = False
    else:
        red_ok = False

    if r1y is not None:
        if r1y >= 30.0:
            red_reason.append(f"直近1年で{_fmt_pct(r1y)}上昇")
        else:
            red_ok = False
    else:
        red_ok = False

    if red_ok:
        return SignalResult(
            signal="red",
            emoji="🔴",
            label="割高・様子見",
            reasons=red_reason,
        )

    # --- 黄 ---------------------------------------------------------------
    neutral_reasons: list[str] = []
    if per_gap is not None:
        neutral_reasons.append(f"PER 乖離 {per_gap:+.1f}%")
    if expense is not None:
        neutral_reasons.append(f"経費率 {_fmt_pct(expense, 2)}")
    if r3m is not None:
        neutral_reasons.append(f"3ヶ月 {_fmt_pct(r3m)}")
    if r1y is not None:
        neutral_reasons.append(f"1年 {_fmt_pct(r1y)}")
    if not neutral_reasons:
        neutral_reasons.append("判定に必要なデータが不足")

    return SignalResult(
        signal="yellow",
        emoji="🟡",
        label="中立",
        reasons=neutral_reasons,
    )


def risk_level(metrics: dict[str, Any]) -> str:
    """標準偏差から 低/中/高 を返す (UI 表示用)."""
    std = metrics.get("std_dev")
    if std is None:
        return "—"
    if std < 12:
        return "低"
    if std < 20:
        return "中"
    return "高"
