import { useCallback, useEffect, useRef, useState } from 'react';
import { apiUrl } from './api';

type ChatMsg = { role: 'user' | 'assistant'; text: string; ok?: boolean };

type Props = {
  onGridMaybeChanged: () => void;
};

export function ChatPanel({ onGridMaybeChanged }: Props) {
  const [messages, setMessages] = useState<ChatMsg[]>([
    {
      role: 'assistant',
      text: 'こんにちは。食材の追加・発注の記録・削除は、ここに日本語で入力してください。「ヘルプ」で例を表示します。',
    },
  ]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);

  const scrollBottom = useCallback(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, []);

  useEffect(() => {
    scrollBottom();
  }, [messages, scrollBottom]);

  async function send() {
    const text = input.trim();
    if (!text || sending) return;

    setInput('');
    setMessages((m) => [...m, { role: 'user', text }]);
    setSending(true);

    try {
      const r = await fetch(apiUrl('/api/chat'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text }),
      });
      const j = (await r.json().catch(() => ({}))) as {
        ok?: boolean;
        reply?: string;
        gridChanged?: boolean;
      };
      const reply =
        typeof j.reply === 'string'
          ? j.reply
          : j.ok === false
            ? 'エラーが発生しました。'
            : '応答を解析できませんでした。';
      setMessages((m) => [
        ...m,
        { role: 'assistant', text: reply, ok: j.ok !== false },
      ]);
      if (j.gridChanged) onGridMaybeChanged();
    } catch {
      setMessages((m) => [
        ...m,
        {
          role: 'assistant',
          text:
            'サーバーに接続できません。開発環境は `npm run dev`、本番は Render の URL と `VITE_API_BASE_URL` 設定を確認してください。',
          ok: false,
        },
      ]);
    } finally {
      setSending(false);
    }
  }

  return (
    <aside className="chat-panel">
      <div className="chat-panel-header">
        <h2>チャット</h2>
        <p className="chat-panel-sub">操作はすべてここからどうぞ</p>
      </div>
      <div className="chat-messages" ref={listRef}>
        {messages.map((msg, i) => (
          <div
            key={i}
            className={
              msg.role === 'user'
                ? 'chat-bubble user'
                : msg.ok === false
                  ? 'chat-bubble assistant err'
                  : 'chat-bubble assistant'
            }
          >
            <span className="chat-role">
              {msg.role === 'user' ? 'あなた' : 'アプリ'}
            </span>
            <pre className="chat-text">{msg.text}</pre>
          </div>
        ))}
        {sending ? (
          <div className="chat-bubble assistant muted">処理中…</div>
        ) : null}
      </div>
      <div className="chat-input-row">
        <textarea
          className="chat-input"
          rows={2}
          value={input}
          placeholder="例: トマト10　／ヘルプ"
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              void send();
            }
          }}
        />
        <button type="button" className="chat-send" disabled={sending} onClick={() => void send()}>
          送信
        </button>
      </div>
    </aside>
  );
}
