import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icons.jsx";
import Markdown from "./Markdown.jsx";
import ForecastChart from "./ForecastChart.jsx";
import ForecastOverview from "./ForecastOverview.jsx";
import ThinkingBlock from "./Thinking.jsx";
import { useCopy } from "./useCopy.js";
import { formatDay, formatElapsed, formatFull, formatTime } from "../time.js";

function UserMessage({ message, showTime, canEdit, onEdit }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(message.content);
  const [copied, copy] = useCopy(message.content);
  const area = useRef(null);

  useEffect(() => {
    const el = area.current;
    if (!editing || !el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 320) + "px";
  }, [draft, editing]);

  useEffect(() => {
    const el = area.current;
    if (editing && el) {
      el.focus();
      el.setSelectionRange(el.value.length, el.value.length);
    }
  }, [editing]);

  const startEdit = () => {
    setDraft(message.content);
    setEditing(true);
  };
  const cancel = () => setEditing(false);
  const submit = () => {
    const text = draft.trim();
    if (!text || !canEdit) return;
    setEditing(false);
    onEdit?.(message.id, text);
  };

  const attachment = message.attachment && (
    <div className="message-attachment">
      <span className="file-chip-icon">XLSX</span> {message.attachment}
    </div>
  );

  return (
    <>
      {showTime && message.ts && (
        <div className="time-label" title={formatFull(message.ts)}>
          <b>{formatDay(message.ts)}</b> {formatTime(message.ts)}
        </div>
      )}
      <div className="message user">
        <div className={`user-col ${editing ? "editing" : ""}`}>
          {editing ? (
            <div className="edit-box">
              {attachment}
              <textarea
                ref={area}
                rows={1}
                value={draft}
                aria-label="Edit your message"
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Escape") cancel();
                  else if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    submit();
                  }
                }}
              />
              <div className="edit-actions">
                <button type="button" className="pill" onClick={cancel}>
                  Cancel
                </button>
                <button type="button" className="pill primary" onClick={submit} disabled={!draft.trim() || !canEdit}>
                  Send
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="bubble-user">
                {attachment}
                {message.content}
              </div>
              <div className="user-actions">
                <button type="button" className="action-btn" onClick={copy} aria-label="Copy message" title="Copy">
                  <Icon name={copied ? "check" : "copy"} size={16} />
                </button>
                {onEdit && (
                  <button
                    type="button"
                    className="action-btn"
                    onClick={startEdit}
                    disabled={!canEdit}
                    aria-label="Edit message"
                    title={canEdit ? "Edit message" : "Wait for the current reply to finish"}
                  >
                    <Icon name="pencil" size={16} />
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </>
  );
}

function AssistantMessage({ message }) {
  const [copied, copy] = useCopy(message.content);
  const [vote, setVote] = useState(null);
  const download = message.download;

  return (
    <div className="message assistant">
      <div className="bubble-assistant">
        {message.thinking && <ThinkingBlock {...message.thinking} />}
        {!message.thinking && Number.isFinite(message.elapsedSeconds) && (
          <div className="think">
            <span className="think-title static">Thought for {formatElapsed(Math.max(message.elapsedSeconds, 1) * 1000)}</span>
          </div>
        )}
        <Markdown text={message.content} />
        {message.chart?.summary ? (
          <ForecastOverview
            summary={message.chart.summary}
            chart={message.chart}
            fullForecast={message.chart.response_kind
              ? message.chart.response_kind === "forecast"
              : /### Statistical sales forecast/i.test(String(message.content || ""))}
          />
        ) : message.chart ? <ForecastChart chart={message.chart} /> : null}
        {download?.url && /^\/api\/download\/[a-f0-9]{32}$/.test(download.url) && (
          <a className="forecast-download" href={download.url} download={download.name}>
            <span className="file-chip-icon">XLSX</span>
            <span>
              <strong>Download sales forecast</strong>
              <small>{download.name}</small>
            </span>
            <span aria-hidden="true">↓</span>
          </a>
        )}
        <div className="actions">
          <button type="button" className="action-btn" onClick={copy} aria-label="Copy" title="Copy">
            <Icon name={copied ? "check" : "copy"} size={16} />
          </button>
          <button
            type="button"
            className={`action-btn ${vote === "up" ? "on" : ""}`}
            onClick={() => setVote(vote === "up" ? null : "up")}
            aria-label="Good response"
          >
            <Icon name="thumbUp" size={16} />
          </button>
          <button
            type="button"
            className={`action-btn ${vote === "down" ? "on" : ""}`}
            onClick={() => setVote(vote === "down" ? null : "down")}
            aria-label="Bad response"
          >
            <Icon name="thumbDown" size={16} />
          </button>
          {message.ts && (
            <span className="msg-time" title={formatFull(message.ts)}>
              {formatTime(message.ts)}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Message({ message, showTime = false, canEdit = false, onEdit }) {
  return message.role === "user" ? (
    <UserMessage message={message} showTime={showTime} canEdit={canEdit} onEdit={onEdit} />
  ) : (
    <AssistantMessage message={message} />
  );
}
