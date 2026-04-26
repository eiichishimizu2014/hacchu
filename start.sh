#!/usr/bin/env bash
# Railway / Render 共通の起動スクリプト
#
# 1. DB が空ならバックグラウンドで update_data を走らせて 103 銘柄をシード
# 2. Streamlit を $PORT で起動
#
set -e

# DB の親ディレクトリを必ず作成 (Volume が未マウントでもフォールバックする)
DB_PATH_RESOLVED="${DB_PATH:-/app/data/etf_data.db}"
DB_DIR=$(dirname "$DB_PATH_RESOLVED")
echo "[start.sh] DB ディレクトリを確認/作成: $DB_DIR"
mkdir -p "$DB_DIR"

echo "[start.sh] DB を初期化"
python -c "from src.database import init_db; init_db()"

# DB の最新メトリクス件数を確認し, 空ならバックフィル
COUNT=$(python -c "from src.database import latest_metrics_df; print(len(latest_metrics_df()))")
echo "[start.sh] 既存の最新メトリクス件数: $COUNT"

if [ "$COUNT" -lt "10" ]; then
  echo "[start.sh] データが乏しいので update_data をバックグラウンド実行"
  python -m scripts.update_data >> /tmp/update_data.log 2>&1 &
fi

PORT="${PORT:-8501}"
echo "[start.sh] Streamlit を 0.0.0.0:$PORT で起動"
exec python -m streamlit run app.py \
    --server.port="$PORT" \
    --server.address=0.0.0.0 \
    --server.headless=true \
    --server.enableCORS=false \
    --server.enableXsrfProtection=false \
    --browser.gatherUsageStats=false
#!/usr/bin/env bash
# Railway / Render 共通の起動スクリプト
#
# 1. DB が空ならバックグラウンドで update_data を走らせて 103 銘柄をシード
# 2. Streamlit を $PORT で起動
#
set -e

echo "[start.sh] DB を初期化"
python -c "from src.database import init_db; init_db()"

# DB の最新メトリクス件数を確認し, 空ならバックフィル
COUNT=$(python -c "from src.database import latest_metrics_df; print(len(latest_metrics_df()))")
echo "[start.sh] 既存の最新メトリクス件数: $COUNT"

if [ "$COUNT" -lt "10" ]; then
  echo "[start.sh] データが乏しいので update_data をバックグラウンド実行"
  python -m scripts.update_data >> /tmp/update_data.log 2>&1 &
fi

PORT="${PORT:-8501}"
echo "[start.sh] Streamlit を 0.0.0.0:$PORT で起動"
exec python -m streamlit run app.py \
    --server.port="$PORT" \
    --server.address=0.0.0.0 \
    --server.headless=true \
    --server.enableCORS=false \
    --server.enableXsrfProtection=false \
    --browser.gatherUsageStats=false
