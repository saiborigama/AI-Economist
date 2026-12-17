import { useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Icon } from "./Icons.jsx";
import { APP_NAME, USER } from "../config.js";

const RECENT_LIMIT = 5;

function InlineInput({ initial = "", placeholder, onCommit, onCancel }) {
  const [value, setValue] = useState(initial);
  const done = useRef(false);

  const finish = (save) => {
    if (done.current) return;
    done.current = true;
    const text = value.trim();
    if (save && text) onCommit(text);
    else onCancel();
  };

  return (
    <input
      className="inline-input"
      autoFocus
      value={value}
      placeholder={placeholder}
      onChange={(e) => setValue(e.target.value)}
      onClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => {
        if (e.key === "Enter") finish(true);
        else if (e.key === "Escape") finish(false);
      }}
      onBlur={() => finish(true)}
    />
  );
}

// Row that behaves like a button but can contain other buttons
function rowProps(onActivate) {
  return {
    role: "button",
    tabIndex: 0,
    onClick: onActivate,
    onKeyDown: (e) => {
      if (e.target !== e.currentTarget) return;
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        onActivate();
      }
    },
  };
}

export default function Sidebar({
  open,
  chats,
  projects,
  activeId,
  activeProjectId,
  theme,
  onNew,
  onSelect,
  onDelete,
  onClose,
  onToggleTheme,
  onSearch,
  onOpenProject,
  onNewInProject,
  onCreateProject,
  onRenameProject,
  onDeleteProject,
}) {
  const [showAll, setShowAll] = useState(false);
  const [projectsOpen, setProjectsOpen] = useState(true);
  const [editing, setEditing] = useState(null); // "new" | project id | null
  const [menu, setMenu] = useState(null);

  const recents = chats.filter((c) => !c.projectId);
  const visible = showAll ? recents : recents.slice(0, RECENT_LIMIT);

  const openMenu = (e, items) => {
    e.stopPropagation();
    const r = e.currentTarget.getBoundingClientRect();
    const h = items.length * 36 + 14;
    const y = r.bottom + 4 + h > window.innerHeight ? r.top - h - 4 : r.bottom + 4;
    setMenu({ x: r.left, y, items });
  };

  return (
    <>
      <aside className={`sidebar ${open ? "open" : ""}`} aria-label="Chat history">
        <div className="sidebar-top">
          <div className="brand">
            <span>{APP_NAME}</span>
            <Icon name="chevronDown" size={14} />
          </div>
          <div className="sidebar-top-actions">
            <button className="icon-btn" onClick={onSearch} aria-label="Search chats">
              <Icon name="search" size={19} />
            </button>
            <button className="icon-btn" onClick={onClose} aria-label="Close sidebar">
              <Icon name="sidebar" size={19} />
            </button>
          </div>
        </div>

        <nav className="sidebar-nav">
          <button className="nav-item" onClick={onNew}>
            <Icon name="edit" size={18} />
            <span>New chat</span>
          </button>
        </nav>

        <div className="sidebar-scroll">
          {/* Recent chats (those not inside a project) */}
          <div className="recent-list">
            {visible.map((chat) => (
              <div
                key={chat.id}
                className={`row ${chat.id === activeId ? "active" : ""}`}
                {...rowProps(() => onSelect(chat.id))}
              >
                <span className="row-title">{chat.title}</span>
                <span className="row-actions">
                  <button
                    aria-label="Chat options"
                    onClick={(e) =>
                      openMenu(e, [
                        { label: "Delete", icon: "trash", danger: true, onClick: () => onDelete(chat.id) },
                      ])
                    }
                  >
                    <Icon name="more" size={16} />
                  </button>
                </span>
              </div>
            ))}
            {recents.length > RECENT_LIMIT && (
              <button className="show-more" onClick={() => setShowAll((v) => !v)}>
                {showAll ? "Show less" : "Show more"}
              </button>
            )}
          </div>

          {/* Projects */}
          <button
            className={`section-head ${projectsOpen ? "" : "collapsed"}`}
            onClick={() => setProjectsOpen((v) => !v)}
            aria-expanded={projectsOpen}
          >
            <span>Projects</span>
            <Icon name="chevronDown" size={14} />
          </button>

          {projectsOpen && (
            <div className="project-list">
              {editing === "new" ? (
                <div className="row">
                  <Icon name="folderPlus" size={18} />
                  <InlineInput
                    placeholder="Project name"
                    onCommit={(name) => {
                      setEditing(null);
                      onCreateProject(name);
                    }}
                    onCancel={() => setEditing(null)}
                  />
                </div>
              ) : (
                <button className="row row-button" onClick={() => setEditing("new")}>
                  <Icon name="folderPlus" size={18} />
                  <span className="row-title">New project</span>
                </button>
              )}

              {projects.map((p) => (
                <div
                  key={p.id}
                  className={`row ${p.id === activeProjectId ? "active" : ""}`}
                  {...rowProps(() => onOpenProject(p.id))}
                >
                  <Icon name="folder" size={18} />
                  {editing === p.id ? (
                    <InlineInput
                      initial={p.name}
                      onCommit={(name) => {
                        setEditing(null);
                        onRenameProject(p.id, name);
                      }}
                      onCancel={() => setEditing(null)}
                    />
                  ) : (
                    <span className="row-title">{p.name}</span>
                  )}
                  {editing !== p.id && (
                    <span className="row-actions">
                      <button
                        aria-label="Project options"
                        onClick={(e) =>
                          openMenu(e, [
                            { label: "Rename", icon: "pencil", onClick: () => setEditing(p.id) },
                            {
                              label: "Delete project",
                              icon: "trash",
                              danger: true,
                              onClick: () => onDeleteProject(p.id),
                            },
                          ])
                        }
                      >
                        <Icon name="more" size={16} />
                      </button>
                      <button
                        aria-label="New chat in project"
                        onClick={(e) => {
                          e.stopPropagation();
                          onNewInProject(p.id);
                        }}
                      >
                        <Icon name="edit" size={16} />
                      </button>
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="sidebar-footer">
          <div className="account">
            <div className="avatar">{USER.name.charAt(0).toUpperCase()}</div>
            <div className="account-text">
              <div className="account-name">{USER.name}</div>
              <div className="account-plan">{USER.plan}</div>
            </div>
            <button
              className="icon-btn"
              onClick={onToggleTheme}
              aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
              title={theme === "dark" ? "Light mode" : "Dark mode"}
            >
              <Icon name={theme === "dark" ? "sun" : "moon"} size={19} />
            </button>
          </div>
          <button className="invite-btn" type="button">
            <Icon name="userPlus" size={16} />
            <span>Invite team members</span>
          </button>
        </div>
      </aside>
      <div className={`backdrop ${open ? "show" : ""}`} onClick={onClose} />

      {menu &&
        createPortal(
          <div className="menu-overlay" onClick={() => setMenu(null)}>
            <div className="menu" style={{ left: menu.x, top: menu.y }} onClick={(e) => e.stopPropagation()}>
              {menu.items.map((it) => (
                <button
                  key={it.label}
                  className={`menu-item ${it.danger ? "danger" : ""}`}
                  onClick={() => {
                    setMenu(null);
                    it.onClick();
                  }}
                >
                  <Icon name={it.icon} size={16} />
                  <span>{it.label}</span>
                </button>
              ))}
            </div>
          </div>,
          document.body
        )}
    </>
  );
}
