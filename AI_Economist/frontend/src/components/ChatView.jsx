import { useEffect, useRef } from "react";
import Message from "./Message.jsx";
import Markdown from "./Markdown.jsx";
import ThinkingBlock from "./Thinking.jsx";
import { dayKey } from "../time.js";

// show a date/time label above a user message after a pause this long, or when the day changes
const TIME_GAP = 30 * 60 * 1000;

export default function ChatView({ messages, loading, stopping, progress, canEdit, onEdit }) {
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, loading]);

  const shown = messages.filter((m) => !m.partial);
  const live = messages.find((m) => m.partial); // partial results while the request is still running

  return (
    <div className="chat-scroll">
      <div className="column">
        {shown.map((m, i) => {
          const prev = shown[i - 1];
          const showTime =
            m.role === "user" && !!m.ts && (!prev?.ts || dayKey(prev.ts) !== dayKey(m.ts) || m.ts - prev.ts > TIME_GAP);
          return <Message key={m.id} message={m} showTime={showTime} canEdit={canEdit} onEdit={onEdit} />;
        })}

        {(loading || live) && (
          <div className="message assistant">
            <div className="bubble-assistant">
              {loading && (
                <ThinkingBlock
                  status="running"
                  steps={progress?.steps ?? []}
                  startedAt={progress?.startedAt}
                  stopping={stopping}
                />
              )}
              {live && <Markdown text={live.content} />}
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>
    </div>
  );
}
