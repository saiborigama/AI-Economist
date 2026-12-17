import Composer from "./Composer.jsx";
import { Icon } from "./Icons.jsx";

function preview(chat) {
  const last = chat.messages[chat.messages.length - 1];
  const text = last?.content?.replace(/\s+/g, " ").trim() ?? "";
  return text.length > 110 ? text.slice(0, 110) + "…" : text;
}

export default function ProjectView({ project, chats, disabled, onSend, onOpenChat }) {
  return (
    <div className="project-view">
      <div className="project-inner">
        <div className="project-head">
          <Icon name="folder" size={28} />
          <h1>{project.name}</h1>
        </div>
      </div>

      <Composer
        onSend={onSend}
        disabled={disabled}
        placeholder={`New chat in ${project.name}`}
        autoFocusKey={project.id}
      />

      <div className="project-inner project-chats">
        {chats.length === 0 ? (
          <p className="project-empty">No chats in this project yet. Start one above.</p>
        ) : (
          chats.map((c) => (
            <button key={c.id} className="project-chat" onClick={() => onOpenChat(c.id)}>
              <span className="pc-title">{c.title}</span>
              <span className="pc-preview">{preview(c)}</span>
            </button>
          ))
        )}
      </div>
    </div>
  );
}
