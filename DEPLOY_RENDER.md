# Render デプロイ手順（スマホ/外部クライアント対応）

## 1. 前提
- このリポジトリを GitHub に push しておく
- Render アカウントを作成済み

## 2. Web Service を作成
1. Render ダッシュボードで `New` -> `Blueprint` を選択
2. このリポジトリを連携して `render.yaml` を読み込む
3. Service 名 `hacchu` で作成（`buildCommand` / `startCommand` は YAML のまま）

## 3. 永続ディスク（SQLite）を設定
SQLite を消さないために、必ずディスクを追加します。

1. Service の `Disks` でディスクを追加
2. `Mount Path` を `/data` に設定
3. `Environment` に `DATA_DIR=/data` を追加

> 無料プランの Web Service では永続ディスクが使えないため、永続化する場合は有料インスタンスが必要です。

## 4. CORS を設定（外部クライアント向け）
`CORS_ORIGINS` に許可するオリジンをカンマ区切りで設定します。

例:
`https://hacchu.onrender.com,https://your-mobile-web.example.com`

- まずブラウザで同一オリジン利用だけなら `https://hacchu.onrender.com` のみで OK
- 空文字のままだと全許可になるため、本番では非推奨です

## 5. クライアント接続先（必要な場合）
このアプリは既定で同一オリジンの `/api/*` を呼びます。
別ドメインのフロントやモバイル Web から API を叩く場合は、ビルド時に以下を設定します。

- `VITE_API_BASE_URL=https://hacchu.onrender.com`

## 6. 動作確認
- ヘルスチェック: `https://<your-service>.onrender.com/api/health`
- 画面: `https://<your-service>.onrender.com/`
- スマホから同 URL にアクセスして利用可能

## 7. API 利用例（外部クライアント）
- 一覧取得: `GET /api/grid`
- チャット操作: `POST /api/chat` with JSON `{ "message": "トマト10" }`
- 発注更新: `POST /api/orders` with JSON `{ "ingredientName": "トマト", "quantity": 10, "date": "2026-04-25" }`

