"""毎晩実行される想定のデータ更新スクリプト.

使い方:
    $ python -m scripts.update_data

Render では cron job として 1日1回 (例: 21:00 JST) 実行する.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

# プロジェクトルートを import パスに追加
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import database as db
from src import data_fetcher as dfetch

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("update_data")


def main() -> int:
    log.info("DB 初期化")
    db.init_db()

    etfs = db.list_etfs()
    log.info("%d 銘柄の指標を取得開始", len(etfs))

    success = 0
    for i, row in enumerate(etfs.itertuples(), start=1):
        metrics = dfetch.fetch_metrics(row.ticker)
        if metrics is None:
            log.warning("[%d/%d] %s: 取得失敗", i, len(etfs), row.ticker)
            continue
        db.insert_metrics(metrics)
        success += 1
        if i % 10 == 0:
            log.info("[%d/%d] 成功 %d", i, len(etfs), success)

    log.info("完了: 成功 %d / 全 %d", success, len(etfs))
    return 0 if success > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
