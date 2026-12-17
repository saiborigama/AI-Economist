import { useEffect, useMemo, useRef, useState } from "react";
import { Icon } from "./Icons.jsx";

export default function SearchModal({ chats, projects, onSelect, onNew, onClose }) {
  const [query, setQuery] = useState("");
  const inputRef = useRef(null);

  useEffect(() => {
    inputRef.current?.focus();
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const projectName = (id) => projects.find((p) => p.id === id)?.name;

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return chats;
    return chats.filter(
      (c) =>
        c.title.toLowerCase().includes(q) ||
        c.messages.some((m) => m.content.toLowerCase().includes(q))
    );
  }, [query, chats]);

  return (
    <div className="search-overlay" onClick={onClose}>
      <div className="search-box" role="dialog" aria-label="Search chats" onClick={(e) => e.stopPropagation()}>
        <div className="search-input-row">
          <Icon name="search" size={18} />
          <input
            ref={inputRef}
            value={query}
            placeholder="Search chats..."
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <div className="search-list">
          {!query && (
            <button className="search-row" onClick={onNew}>
              <Icon name="edit" size={18} />
              <span className="grow">New chat</span>
            </button>
          )}
          <div className="search-label">{query ? "Results" : "Recent"}</div>
          {results.length === 0 && <div className="search-none">No chats found</div>}
          {results.map((c) => (
            <button key={c.id} className="search-row" onClick={() => onSelect(c.id)}>
              <Icon name="message" size={18} />
              <span className="grow">{c.title}</span>
              {c.projectId && projectName(c.projectId) && (
                <span className="meta">{projectName(c.projectId)}</span>
              )}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
