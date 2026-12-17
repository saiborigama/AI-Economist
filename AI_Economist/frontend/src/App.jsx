import { useEffect, useMemo, useRef, useState } from "react";
import Sidebar from "./components/Sidebar.jsx";
import ChatView from "./components/ChatView.jsx";
import Composer from "./components/Composer.jsx";
import ProjectView from "./components/ProjectView.jsx";
import SearchModal from "./components/SearchModal.jsx";
import { Icon } from "./components/Icons.jsx";
import { sendMessage, uploadWorkbook, stopJob } from "./api.js";
import { MODEL_NAME } from "./config.js";

const CHATS_KEY = "chat-ui:chats";
const PROJECTS_KEY = "chat-ui:projects";
const THEME_KEY = "chat-ui:theme";
const ATTACHMENTS_KEY = "chat-ui:attachments";

// wording for the "Running …" step in the Thinking panel
const MODE_LABELS = {
  auto: "economic forecast",
  cached: "saved economic assessment",
  statistical: "historical forecast",
};

const uid = () => Math.random().toString(36).slice(2, 10);
const isMobile = () => window.innerWidth < 768;
const makeTitle = (text) => (text.length > 40 ? text.slice(0, 40) + "…" : text);

function readJSON(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

function writeJSON(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* storage unavailable */
  }
}

function initialTheme() {
  const saved = readJSON(THEME_KEY, null);
  if (saved === "light" || saved === "dark") return saved;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export default function App() {
  const [chats, setChats] = useState(() => readJSON(CHATS_KEY, []));
  const [projects, setProjects] = useState(() => readJSON(PROJECTS_KEY, []));
  const [activeId, setActiveId] = useState(null); // open chat (null = none)
  const [activeProjectId, setActiveProjectId] = useState(null); // open project page
  const [runs, setRuns] = useState({});
  const running = useRef(new Map());
  const patchRun = (chatId, patch) => setRuns(prev => ({...prev, [chatId]: {...prev[chatId], ...patch}}));
  const [attachments, setAttachments] = useState(() => readJSON(ATTACHMENTS_KEY, {}));
  const [shareAttachments,setShareAttachments] = useState({});
  const cleared = useRef(new Set());
  const [mode, setMode] = useState("auto");
  const [theme, setTheme] = useState(initialTheme);
  const [sidebarOpen, setSidebarOpen] = useState(() => window.innerWidth >= 768);
  const [searchOpen, setSearchOpen] = useState(false);

  useEffect(() => writeJSON(ATTACHMENTS_KEY, attachments), [attachments]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    writeJSON(THEME_KEY, theme);
  }, [theme]);

  useEffect(() => writeJSON(CHATS_KEY, chats), [chats]);
  useEffect(() => writeJSON(PROJECTS_KEY, projects), [projects]);

  // Ctrl/Cmd + K opens search
  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const activeChat = useMemo(() => chats.find((c) => c.id === activeId) ?? null, [chats, activeId]);
  const messages = activeChat?.messages ?? [];
  // project the current view belongs to (open chat's project, or the open project page)
  const projectId = activeChat ? activeChat.projectId ?? null : activeProjectId;
  const project = projects.find((p) => p.id === projectId) ?? null;
  const projectChats = useMemo(
    () => (project ? chats.filter((c) => c.projectId === project.id) : []),
    [chats, project]
  );
  const activeRun = runs[activeId];
  const loading = Boolean(activeRun);
  const stopping = Boolean(activeRun?.stopping);
  const partial = activeRun?.partial ?? null;
  const progress = activeRun?.progress ?? null;
  const loadingCount = Object.keys(runs).length;

  const closeOnMobile = () => {
    if (isMobile()) setSidebarOpen(false);
  };

  const appendMessage = (chatId, msg) =>
    setChats((prev) => prev.map((c) => (c.id === chatId ? { ...c, messages: [...c.messages, msg] } : c)));

  const handleStop = async () => {
    const run = running.current.get(activeId);
    if (!run || run.cancelled) return;
    run.cancelled = true;
    patchRun(activeId,{stopping:true});
    if (run.phase === "upload") {
      run.controller.abort();
      return;
    }
    try {
      await stopJob(run.id);
    } catch {
      run.cancelled = false;
      patchRun(run.chatId,{stopping:false});
    }
  };

  /* Runs one request for `history` (already stored in the chat) and appends the reply. */
  const execute = async (chatId, history, file, share = false) => {
    if (running.current.has(chatId)) return;
    const selectedMode = mode;

    const startedAt = Date.now();
    const run = {
      chatId,
      id: crypto.randomUUID().replaceAll("-", ""),
      controller: new AbortController(),
      phase: file ? "upload" : "request",
      cancelled: false,
      sawPartial: false,
      steps: [],
    };
    running.current.set(chatId,run);

    // Thinking panel: every step is something that really happened (or that the backend reported)
    const addStep = (text) => {
      const clean = String(text ?? "").replace(/\s+/g, " ").trim().slice(0, 240);
      if (!clean || run.steps[run.steps.length - 1]?.text === clean) return;
      run.steps.push({ text: clean, t: Date.now() - startedAt });
      patchRun(chatId,{progress:{chatId,startedAt,steps:[...run.steps]}});
    };
    const thinking = (status) => ({ status, duration: Date.now() - startedAt, steps: [...run.steps] });

    patchRun(chatId,{stopping:false,partial:null});
    addStep("Request submitted");

    try {
      let uploadId = cleared.current.has(chatId) ? undefined : attachments[chatId]?.id;
      if (file) {
        addStep(`Uploading ${file.name}`);
        const uploaded = await uploadWorkbook(file, run.controller.signal);
        if (run.cancelled) throw new DOMException("Stopped", "AbortError");
        uploadId = uploaded.id;
        setAttachments((prev) => ({ ...prev, [chatId]: uploaded }));
        setShareAttachments(prev=>({...prev,[chatId]:share}));
        addStep("Attachment received");
      }
      run.phase = "request";
      if (run.cancelled) throw new DOMException("Stopped", "AbortError");
      addStep(`Preparing ${MODE_LABELS[selectedMode] ?? "analysis"}`);

      const reply = await sendMessage(
        chatId,
        history.map(({ role, content, attachment }) => ({ role, content, attachment: Boolean(attachment) })),
        selectedMode,
        run.id,
        uploadId,
        cleared.current.has(chatId) && !uploadId,
        (content) => {
          if (run.cancelled) return;
          if (!run.sawPartial) {
            run.sawPartial = true;
            addStep("Partial results received");
          }
          patchRun(chatId,{partial:{chatId,content}});
        },
        (text) => {
          if (!run.cancelled) addStep(text);
        },
        share
      );
      cleared.current.delete(chatId);
      appendMessage(chatId, {
        id: uid(),
        role: "assistant",
        ts: Date.now(),
        thinking: thinking(reply.stopped ? "stopped" : "done"),
        ...reply,
      });
    } catch (err) {
      appendMessage(chatId, {
        id: uid(),
        role: "assistant",
        ts: Date.now(),
        thinking: thinking(run.cancelled ? "stopped" : "error"),
        content: run.cancelled
          ? "Request stopped. No new forecast was published."
          : `Unable to complete the request: ${err.message}`,
      });
    } finally {
      running.current.delete(chatId);
      setRuns(prev => { const next = {...prev}; delete next[chatId]; return next; });
    }
  };

  const handleSend = async (text, file = null, share = false) => {
    if (activeId && running.current.has(activeId)) return;
    const userMsg = { id: uid(), role: "user", content: text, ts: Date.now(), attachment: file?.name };
    let chatId = activeId;
    let history;

    if (!chatId) {
      chatId = uid();
      history = [userMsg];
      setChats((prev) => [{ id: chatId, title: makeTitle(text), projectId: projectId ?? null, messages: history }, ...prev]);
      setActiveId(chatId);
    } else {
      history = [...messages, userMsg];
      appendMessage(chatId, userMsg);
    }
    await execute(chatId, history, file, share);
  };

  /* Edit an earlier prompt: everything after it is dropped and the edited prompt is sent again. */
  const handleEdit = (messageId, text) => {
    if (!activeChat || running.current.has(activeChat.id)) return;
    const idx = messages.findIndex((m) => m.id === messageId);
    if (idx < 0 || messages[idx].role !== "user") return;

    const chatId = activeChat.id;
    const edited = { ...messages[idx], content: text, ts: Date.now(), edited: true };
    const history = [...messages.slice(0, idx), edited];

    // a workbook uploaded in a message that is now removed must not stay attached to this chat
    if (messages.slice(idx + 1).some((m) => m.attachment)) clearFile(chatId);

    setChats((prev) =>
      prev.map((c) =>
        c.id === chatId ? { ...c, title: idx === 0 ? makeTitle(text) : c.title, messages: history } : c
      )
    );
    execute(chatId, history, null, Boolean(shareAttachments[chatId]));
  };

  const clearFile = (chatId = activeId) => {
    if (!chatId) return;
    cleared.current.add(chatId);
    setShareAttachments(prev=>({...prev,[chatId]:false}));
    setAttachments((prev) => {
      const next = { ...prev };
      delete next[chatId];
      return next;
    });
  };

  /* ----- navigation ----- */
  const openChat = (id) => {
    setActiveId(id);
    setActiveProjectId(null);
    setSearchOpen(false);
    closeOnMobile();
  };

  const newChat = () => {
    setActiveId(null);
    setActiveProjectId(null);
    setSearchOpen(false);
    closeOnMobile();
  };

  const openProject = (id) => {
    setActiveId(null);
    setActiveProjectId(id);
    closeOnMobile();
  };

  /* ----- chats ----- */
  const deleteChat = (id) => {
    if (running.current.has(id)) { window.alert("Stop this conversation before deleting it."); return; }
    clearFile(id);
    setChats((prev) => prev.filter((c) => c.id !== id));
    if (id === activeId) setActiveId(null);
  };

  /* ----- projects ----- */
  const createProject = (name) => {
    const id = uid();
    setProjects((prev) => [{ id, name }, ...prev]);
    openProject(id);
  };

  const renameProject = (id, name) =>
    setProjects((prev) => prev.map((p) => (p.id === id ? { ...p, name } : p)));

  const deleteProject = (id) => {
    const p = projects.find((x) => x.id === id);
    if (chats.some(c=>c.projectId===id && running.current.has(c.id))) { window.alert("Stop running chats before deleting this project."); return; }
    if (!window.confirm(`Delete project "${p?.name}" and all of its chats?`)) return;
    setProjects((prev) => prev.filter((x) => x.id !== id));
    setChats((prev) => prev.filter((c) => c.projectId !== id));
    if (projectId === id) {
      setActiveId(null);
      setActiveProjectId(null);
    }
  };

  let body;
  if (activeChat) {
    body = (
      <>
        <ChatView
          messages={
            loading && partial?.chatId === activeId
              ? [...messages, { id: "partial-result", role: "assistant", content: partial.content, partial: true }]
              : messages
          }
          loading={loading}
          stopping={stopping}
          progress={progress?.chatId === activeId ? progress : null}
          canEdit={!loading}
          onEdit={handleEdit}
        />
        <Composer
          onSend={handleSend}
          onStop={handleStop}
          busy={loading}
          stopping={stopping}
          disabled={loading}
          autoFocusKey={activeId}
          activeFile={attachments[activeId]}
          shareAttachment={Boolean(shareAttachments[activeId])}
          onShareAttachment={v=>setShareAttachments(prev=>({...prev,[activeId]:v}))}
          onClearFile={() => clearFile()}
        />
      </>
    );
  } else if (project) {
    body = (
      <ProjectView
        project={project}
        chats={projectChats}
        disabled={false}
        onSend={handleSend}
        onOpenChat={openChat}
      />
    );
  } else {
    body = (
      <div className="empty">
        <h1>How can AI Economist help?</h1>
        <p className="economist-intro">
          Analyse automobile markets, explore economic linkages, forecast sales, or work with your own data.
        </p>
        <div className="forecast-suggestions">
          {["Forecast Two Wheelers sales for the next 3 months", "List available sales targets", "Explain automobile industry demand linkages", "Research recent Indian automobile market developments"].map((q) => (
            <button key={q} onClick={() => handleSend(q)}>{q}</button>
          ))}
        </div>
        <Composer onSend={handleSend} disabled={false} autoFocusKey="new" />
      </div>
    );
  }

  return (
    <div className="app">
      <Sidebar
        open={sidebarOpen}
        chats={chats.map(c=>runs[c.id]?{...c,title:"• "+c.title}:c)}
        projects={projects}
        activeId={activeId}
        activeProjectId={projectId}
        theme={theme}
        onNew={newChat}
        onSelect={openChat}
        onDelete={deleteChat}
        onClose={() => setSidebarOpen(false)}
        onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
        onSearch={() => setSearchOpen(true)}
        onOpenProject={openProject}
        onNewInProject={openProject}
        onCreateProject={createProject}
        onRenameProject={renameProject}
        onDeleteProject={deleteProject}
      />

      <main className="main">
        <header className="topbar">
          <div className="topbar-left">
            {!sidebarOpen && (
              <>
                <button className="icon-btn" onClick={() => setSidebarOpen(true)} aria-label="Open sidebar">
                  <Icon name="sidebar" />
                </button>
                <button className="icon-btn" onClick={newChat} aria-label="New chat">
                  <Icon name="edit" />
                </button>
              </>
            )}
            <div className="model-pill">
              <span>{MODEL_NAME}</span>
            </div>
          </div>
          {loadingCount > 0 && <span className="running-chats" role="status">{loadingCount} active {loadingCount === 1 ? "chat" : "chats"}</span>}
          <select
            className="forecast-mode"
            aria-label="Forecast mode"
            value={mode}
            disabled={false}
            onChange={(e) => setMode(e.target.value)}
          >
            <option value="auto">Economic forecast</option>
            <option value="cached">Saved economic assessment</option>
            <option value="statistical">Historical forecast</option>
          </select>
        </header>
        {body}
      </main>

      {searchOpen && (
        <SearchModal
          chats={chats}
          projects={projects}
          onSelect={openChat}
          onNew={newChat}
          onClose={() => setSearchOpen(false)}
        />
      )}
    </div>
  );
}
