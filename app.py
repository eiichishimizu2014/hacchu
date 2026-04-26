"""ETF スクリーニングアプリ (Streamlit).

起動:
    $ streamlit run app.py

主な画面:
    - ヘッダー: カテゴリタブ
    - 左サイドバー: 必須スライダー5項目 + 詳細指標の折りたたみ
    - 中央: 信号機付き ETF 一覧 + チャットで追加された指標列
    - 下部: 常設チャットウィンドウ (指標追加/削除/質問)

データフロー:
    起動時に SQLite を初期化 → `latest_metrics_df` を読み込み →
    スライダー/カテゴリでフィルタ → 信号機ロジックで判定 → 表示.
    データが空ならバナーから「今すぐ取得」でバックフィル可能.
"""
from __future__ import annotations

import logging

import pandas as pd
import streamlit as st

from src import claude_client
from src import database as db
from src import data_fetcher as dfetch
from src import indicator_manager as im
from src.config import CATEGORIES, DETAILED_METRICS
from src.signal_logic import judge, risk_level

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# ---------------------------------------------------------------------------
# 基本セットアップ
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="ETF スクリーナー",
    page_icon="🟢",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource
def _bootstrap():
    db.init_db()
    return True


_bootstrap()


def _load_etfs(category: str) -> pd.DataFrame:
    etfs = db.list_etfs(category=category if category != "all" else None)
    metrics = db.latest_metrics_df()
    if metrics.empty:
        # データ未取得状態: etfs だけ返す
        return etfs
    merged = etfs.merge(metrics, on="ticker", how="left", suffixes=("", "_m"))
    # name が NULL なら etfs の name を使う
    if "name_m" in merged.columns:
        merged["name"] = merged["name"].fillna(merged["name_m"])
        merged = merged.drop(columns=["name_m"])
    merged = im.merge_into_metrics(merged)
    return merged


def _apply_filters(df: pd.DataFrame, filters: dict) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()

    def _between(col: str, lo: float, hi: float):
        nonlocal out
        if col not in out.columns:
            return
        series = out[col]
        mask = series.between(lo, hi) | series.isna()
        out = out[mask]

    _between("expense_ratio", 0.0, filters["expense_ratio_max"])
    if "aum_usd" in out.columns:
        mask = (out["aum_usd"] >= filters["aum_min_usd"]) | out["aum_usd"].isna()
        out = out[mask]
    _between("dividend_yield", *filters["dividend_yield_range"])
    _between("return_1y", *filters["return_1y_range"])
    _between("beta", *filters["beta_range"])

    # チャット経由のカスタムフィルタ
    for f in filters.get("custom", []):
        field = f["field"]
        if field not in out.columns:
            continue
        op = f["op"]
        val = f["value"]
        series = out[field]
        if op == "<=":
            out = out[(series <= val) | series.isna()]
        elif op == ">=":
            out = out[(series >= val) | series.isna()]
        elif op == "==":
            out = out[(series == val) | series.isna()]
        elif op == "range" and isinstance(val, (list, tuple)) and len(val) == 2:
            out = out[series.between(val[0], val[1]) | series.isna()]
    return out


# ---------------------------------------------------------------------------
# セッション状態
# ---------------------------------------------------------------------------
if "chat_messages" not in st.session_state:
    st.session_state.chat_messages = []
if "custom_filters" not in st.session_state:
    st.session_state.custom_filters = []
if "selected_category" not in st.session_state:
    st.session_state.selected_category = "all"
if "selected_ticker" not in st.session_state:
    st.session_state.selected_ticker = None


# ---------------------------------------------------------------------------
# ヘッダー (カテゴリタブ)
# ---------------------------------------------------------------------------
st.title("🟢 ETF スクリーナー")
st.caption("初心者でも一目で割安/割高が分かる. スライダーとチャットで条件を自在に.")

cat_cols = st.columns(len(CATEGORIES) + 1)
labels = [("all", "すべて")] + list(CATEGORIES.items())
for col, (cat_key, cat_name) in zip(cat_cols, labels):
    with col:
        is_selected = st.session_state.selected_category == cat_key
        if st.button(
            ("★ " if is_selected else "") + cat_name,
            key=f"cat_{cat_key}",
            use_container_width=True,
            type="primary" if is_selected else "secondary",
        ):
            st.session_state.selected_category = cat_key
            st.rerun()

selected_cat = st.session_state.selected_category

# ---------------------------------------------------------------------------
# サイドバー (スライダー + 詳細指標)
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("🎛 必須フィルター")

    expense_max = st.slider(
        "経費率 最大 (%)", 0.0, 1.0, 1.0, 0.05,
        help="低いほどコストが安くて有利. 0.2% 以下が目安.",
    )
    aum_min_m = st.slider(
        "最低 純資産総額 (億円 / 百万USD)",
        0.0, 50000.0, 0.0, 100.0,
        help="流動性の目安. 単位は百万USDまたは元通貨による."
    )
    div_lo, div_hi = st.slider(
        "配当利回り (%)", 0.0, 10.0, (0.0, 10.0), 0.1,
    )
    r1_lo, r1_hi = st.slider(
        "直近1年リターン (%)", -30.0, 50.0, (-30.0, 50.0), 1.0,
    )
    b_lo, b_hi = st.slider(
        "ベータ値", 0.0, 2.0, (0.0, 2.0), 0.05,
    )

    with st.expander("🧪 詳細指標 (折りたたみ)"):
        st.caption("表示/非表示はチャットでも切り替え可能.")
        for m in DETAILED_METRICS:
            key = f"detail_{m}"
            default = st.session_state.get(key, False)
            st.checkbox(m, value=default, key=key)

    if st.button("🔄 データを今すぐ取得 (数分かかります)", use_container_width=True):
        with st.status("yfinance からデータを取得中...", expanded=True) as status:
            etfs = db.list_etfs()
            progress = st.progress(0.0)
            count = 0
            for i, row in enumerate(etfs.itertuples()):
                status.write(f"{row.ticker} …")
                m = dfetch.fetch_metrics(row.ticker)
                if m is not None:
                    db.insert_metrics(m)
                    count += 1
                progress.progress((i + 1) / len(etfs))
            status.update(label=f"取得完了 ({count}/{len(etfs)})", state="complete")
        st.rerun()

filters = {
    "expense_ratio_max": expense_max,
    "aum_min_usd": aum_min_m * 1_000_000,  # 百万単位→USD
    "dividend_yield_range": (div_lo, div_hi),
    "return_1y_range": (r1_lo, r1_hi),
    "beta_range": (b_lo, b_hi),
    "custom": st.session_state.custom_filters,
}

# ---------------------------------------------------------------------------
# 中央: 一覧 or 詳細
# ---------------------------------------------------------------------------

selected_ticker = st.session_state.selected_ticker
if selected_ticker:
    # ---- 詳細画面 -----------------------------------------------------
    st.divider()
    col_back, _ = st.columns([1, 9])
    if col_back.button("← 一覧に戻る"):
        st.session_state.selected_ticker = None
        st.rerun()

    meta = db.get_etf(selected_ticker) or {"ticker": selected_ticker}
    metrics_hist = db.metrics_for_ticker(selected_ticker)
    latest = metrics_hist.iloc[-1].to_dict() if not metrics_hist.empty else {}
    full = {**meta, **latest}
    result = judge(full)

    st.subheader(f"{result.emoji} {selected_ticker} — {full.get('name', '')}")
    st.markdown(f"### 判定: **{result.label}**")
    for r in result.reasons:
        st.markdown(f"- {r}")

    m_cols = st.columns(4)
    m_cols[0].metric("経費率", f"{full.get('expense_ratio', '—')}%" if full.get('expense_ratio') is not None else "—")
    m_cols[1].metric("配当利回り", f"{full.get('dividend_yield', '—')}%" if full.get('dividend_yield') is not None else "—")
    m_cols[2].metric("1年リターン", f"{full.get('return_1y', 0):.1f}%" if full.get('return_1y') is not None else "—")
    m_cols[3].metric("シャープ", f"{full.get('sharpe_ratio', 0):.2f}" if full.get('sharpe_ratio') is not None else "—")

    with st.expander("📈 過去5年の価格チャート", expanded=True):
        hist = dfetch.fetch_history(selected_ticker, period="5y")
        if hist is None or hist.empty:
            st.info("価格履歴が取得できませんでした.")
        else:
            st.line_chart(hist["Close"])

    with st.expander("🧱 構成銘柄・セクター配分"):
        holdings = dfetch.fetch_holdings(selected_ticker)
        if not holdings:
            st.info("この銘柄では構成情報が取得できませんでした.")
        else:
            if "sector_weightings" in holdings:
                st.markdown("**セクター配分**")
                st.bar_chart(pd.Series(holdings["sector_weightings"]))
            if "top_holdings" in holdings:
                st.markdown("**トップホールディングス**")
                st.dataframe(pd.DataFrame(holdings["top_holdings"]))
            if "asset_classes" in holdings:
                st.markdown("**資産クラス**")
                st.dataframe(pd.Series(holdings["asset_classes"]).rename("weight"))

    with st.expander("📜 全指標"):
        if metrics_hist.empty:
            st.info("まだデータが取得されていません。左の「データを今すぐ取得」を押してください。")
        else:
            st.dataframe(metrics_hist.T, use_container_width=True)

else:
    # ---- 一覧画面 -----------------------------------------------------
    data = _load_etfs(selected_cat)

    if data.empty or "expense_ratio" not in data.columns:
        st.warning(
            "まだ指標データがありません。左サイドバーの「データを今すぐ取得」を押して初期取得してください。"
        )
        if not data.empty:
            st.dataframe(data[["ticker", "name", "category", "description"]])

    else:
        filtered = _apply_filters(data, filters)

        st.markdown(f"**{len(filtered)} 銘柄** が条件に合致 (全 {len(data)} 銘柄中)")

        visible_extra = im.visible_indicators_df()
        extra_cols = visible_extra["key"].tolist() if not visible_extra.empty else []

        # カード風の行表示
        header_cols = st.columns([0.5, 2, 1, 1, 1, 1, 1] + [1] * len(extra_cols) + [0.8])
        header_cols[0].markdown("**信号**")
        header_cols[1].markdown("**ティッカー / 名称**")
        header_cols[2].markdown("**経費率**")
        header_cols[3].markdown("**配当**")
        header_cols[4].markdown("**1年R**")
        header_cols[5].markdown("**β**")
        header_cols[6].markdown("**リスク**")
        for i, k in enumerate(extra_cols):
            header_cols[7 + i].markdown(f"**{visible_extra.iloc[i]['display_name']}**")
        header_cols[-1].markdown("**詳細**")
        st.divider()

        for _, row in filtered.iterrows():
            row_dict = row.to_dict()
            result = judge(row_dict)
            cols = st.columns([0.5, 2, 1, 1, 1, 1, 1] + [1] * len(extra_cols) + [0.8])
            cols[0].markdown(f"## {result.emoji}")
            cols[1].markdown(
                f"**{row_dict.get('ticker')}**  \n"
                f"{row_dict.get('name') or ''}  \n"
                f"<small>{row_dict.get('description') or ''}</small>",
                unsafe_allow_html=True,
            )

            def _fmt(v, suffix="", digits=2):
                if v is None or pd.isna(v):
                    return "—"
                return f"{v:.{digits}f}{suffix}"

            cols[2].write(_fmt(row_dict.get("expense_ratio"), "%", 2))
            cols[3].write(_fmt(row_dict.get("dividend_yield"), "%", 2))
            cols[4].write(_fmt(row_dict.get("return_1y"), "%", 1))
            cols[5].write(_fmt(row_dict.get("beta"), "", 2))
            cols[6].write(risk_level(row_dict))
            for i, k in enumerate(extra_cols):
                cols[7 + i].write(_fmt(row_dict.get(k), "", 2))
            if cols[-1].button("開く", key=f"open_{row_dict['ticker']}"):
                st.session_state.selected_ticker = row_dict["ticker"]
                st.rerun()

            with st.expander("なぜこの判定？"):
                st.markdown(f"**{result.label}**")
                for r in result.reasons:
                    st.markdown(f"- {r}")
            st.divider()


# ---------------------------------------------------------------------------
# 常設チャットウィンドウ (下部)
# ---------------------------------------------------------------------------
st.divider()
st.subheader("💬 チャット (指標追加・削除・質問)")
st.caption("例: 「シャープレシオも表示して」「経費率0.1%以下だけに絞って」「VTIについて教えて」")

chat_container = st.container()
with chat_container:
    for msg in st.session_state.chat_messages[-6:]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

user_input = st.chat_input("自然言語で指示してください…")
if user_input:
    st.session_state.chat_messages.append({"role": "user", "content": user_input})

    intent = claude_client.parse_intent(user_input)
    reply_parts: list[str] = []

    if intent.action == "add_indicator" and intent.indicator:
        ok, msg = im.add_and_populate(
            key=intent.indicator.get("key", ""),
            display_name=intent.indicator.get("display_name", ""),
            description=intent.indicator.get("description", ""),
        )
        reply_parts.append(msg)
    elif intent.action == "remove_indicator" and intent.indicator:
        ok, msg = im.remove_indicator(intent.indicator.get("key", ""))
        reply_parts.append(msg)
    elif intent.action == "set_filter" and intent.filter:
        st.session_state.custom_filters.append(intent.filter)
        reply_parts.append(
            f"フィルタを追加しました: {intent.filter.get('field')} "
            f"{intent.filter.get('op')} {intent.filter.get('value')}"
        )
    else:
        # 一般質問 → Claude にそのまま回答させる
        history = [
            {"role": m["role"], "content": m["content"]}
            for m in st.session_state.chat_messages[-10:-1]
        ]
        reply_parts.append(claude_client.chat(intent.query or user_input, history=history))

    reply = "\n\n".join(reply_parts)
    st.session_state.chat_messages.append({"role": "assistant", "content": reply})
    st.rerun()
