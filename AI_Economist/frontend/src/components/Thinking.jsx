import { useEffect, useId, useState } from "react";
import { Icon } from "./Icons.jsx";
import { formatElapsed } from "../time.js";

/* Collapsible "Thinking" block.
   - While a request runs: shimmering "Thinking…" label. Click it to see the steps so far.
   - After the reply: "Thought for 14s". Click it to review the steps again.
   `steps` is [{ text, t }] where t = milliseconds since the request started. */

function useTick(active) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return undefined;
    setNow(Date.now());
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  return now;
}

// Keep the original compact Thinking display, but present answer preparation
// naturally in both current and previously saved conversations.
function stepLabel(value) {
  const text = String(value ?? "");
  if (/\bclient[- ](?:report|dashboard)\b/i.test(text)) return "Preparing your answer";
  if (/^report completed$/i.test(text.trim())) return "Answer ready";
  return text;
}

const stepTime = (ms) => (ms < 1000 ? "<1s" : formatElapsed(ms));

export default function ThinkingBlock({
  steps = [],
  status = "running", // running | done | stopped | error
  duration = 0,
  startedAt,
  stopping = false,
}) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const running = status === "running";
  const now = useTick(running);
  const total = running ? now - (startedAt ?? now) : duration;

  const rows = steps.map((s, i) => {
    const end = i + 1 < steps.length ? steps[i + 1].t : total;
    return { text: stepLabel(s.text), state: running && i === steps.length - 1 ? "active" : "done", ms: Math.max(0, end - s.t) };
  });
  if (status === "stopped") rows.push({ text: "Stopped", state: "stopped" });
  if (status === "error") rows.push({ text: "Could not complete the request", state: "error" });

  const doneLabel =
    status === "stopped"
      ? `Stopped after ${formatElapsed(duration)}`
      : status === "error"
      ? `Ended after ${formatElapsed(duration)}`
      : `Thought for ${formatElapsed(Math.max(duration, 1000))}`;

  return (
    <div className="think">
      <button
        type="button"
        className="think-toggle"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
      >
        {running ? (
          <span className="thinking-label" role="status" aria-live="polite">
            <span className="thinking-shimmer">{stopping ? "Stopping" : "Thinking"}</span>
            <span className="thinking-ellipsis" aria-hidden="true">
              <i>·</i>
              <i>·</i>
              <i>·</i>
            </span>
            <span className="thinking-time">{formatElapsed(Math.max(0, total))}</span>
          </span>
        ) : (
          <span className="think-title">{doneLabel}</span>
        )}
        <Icon name="chevronDown" size={14} />
      </button>

      {open && (
        <div id={panelId} className="think-panel">
          <ol className="think-steps">
            {rows.map((r, i) => (
              <li key={i} className={`think-step ${r.state}`}>
                <span className="step-mark" aria-hidden="true" />
                <span className="step-text">{r.text}</span>
                {r.ms !== undefined && <span className="step-time">{stepTime(r.ms)}</span>}
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}
