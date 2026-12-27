/* LLM Hub app. Plain JS, no build step. Every API call goes to the local server, which checks the session cookie. */
"use strict";

// ---------- helpers ----------

const ICONS = {
  logo: '<svg class="logo" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="#534AB7"/><path d="M9 11h14v8h-6l-4 4v-4H9z" fill="#fff"/></svg>',
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
  down: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m6 9 6 6 6-6"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 5 5 9-10"/></svg>',
  ok: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/></svg>',
  warn: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4 2.5 20h19z"/><path d="M12 10v4M12 17v.5"/></svg>',
  fail: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="m9 9 6 6M15 9l-6 6"/></svg>',
  skip: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M8 12h8"/></svg>',
  gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
  back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m15 18-6-6 6-6"/></svg>',
  refresh: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/></svg>',
  play: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M7 5v14l11-7z"/></svg>',
  x: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18"/></svg>',
};

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "html") el.innerHTML = value; // only ever trusted markup: icons or sanitized markdown
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (value === true) el.setAttribute(key, "");
    else el.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child === undefined || child === null || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

const icon = (name) => h("span", { class: "icon", html: ICONS[name], "aria-hidden": "true" });

function markdown(text) {
  const div = h("div", { class: "md" });
  if (window.LLMHubMarkdown && window.marked && window.DOMPurify) {
    div.innerHTML = window.LLMHubMarkdown.render(text || ""); // sanitized; formulas rendered by KaTeX (markdown.js)
    div.querySelectorAll("a").forEach((a) => { a.target = "_blank"; a.rel = "noopener noreferrer"; });
  } else {
    div.textContent = text || "";
  }
  return div;
}

function nameOf(agent) {
  if (agent && agent.includes("+")) return listNames(agent.split("+").map(nameOf));  // a review round
  if (agent && agent.includes("/")) {  // a seat: "claude/backend" reads "backend (Claude)"
    const [provider, seat] = agent.split("/", 2);
    return `${seat} (${nameOf(provider)})`;
  }
  return { claude: "Claude", gpt: "GPT", gemini: "Gemini", grok: "Grok", human: "You", none: "Nobody" }[agent] || agent.charAt(0).toUpperCase() + agent.slice(1);
}

// Names in a sentence: "Claude and GPT", "Claude, GPT and Gemini" ("or" for a choice).
function listNames(names, word = "and") {
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} ${word} ${names[names.length - 1]}` : (names[0] || "");
}

// The current hub's models in a sentence.
const models = (word = "and") => listNames((state.agents || []).filter((a) => a !== "human").map(nameOf), word) || `Claude ${word} GPT`;

// The provider behind an author or hand-off, for colours: "claude/backend" -> "claude".
const providerOf = (who) => (who || "").split("+")[0].split("/")[0];

function waitingLabel(thread) {
  if (thread.status === "resolved") return "Closed";
  if (thread.status === "open" && thread.round) return `Review round · waiting for ${listNames(thread.round.pending.map(nameOf))}`;
  if (thread.awaiting === "human") return "Waiting for you";
  if (thread.awaiting === "none" || !thread.awaiting) return "Nothing pending";
  return `Waiting for ${nameOf(thread.awaiting)}`;
}

function ago(ts) {
  if (!ts) return "";
  const seconds = (Date.now() - new Date(ts).getTime()) / 1000;
  if (!isFinite(seconds)) return "";
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  if (seconds < 7 * 86400) return `${Math.floor(seconds / 86400)} d ago`;
  return new Date(ts).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function when(ts) {
  if (!ts) return "";
  const d = new Date(ts);
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function toast(message, kind = "") {
  const el = h("div", { class: `toast ${kind}` }, message);
  document.getElementById("toasts").append(el);
  setTimeout(() => el.remove(), kind === "bad" ? 7000 : 4000);
}

class ApiError extends Error {
  constructor(status, data) {
    super((data && data.error) || `Something went wrong (${status}).`);
    this.status = status;
    this.data = data || {};
  }
}

async function api(path, { method = "GET", body } = {}) {
  let response;
  try {
    response = await fetch(path, {
      method,
      credentials: "same-origin",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, { error: "Can't reach the LLM Hub app. Open it again from your Applications folder." });
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(response.status, data);
  return data;
}

async function busy(button, fn) {
  button.setAttribute("aria-busy", "true");
  try { return await fn(); } finally { button.removeAttribute("aria-busy"); }
}

// ---------- state ----------

const state = {
  hub: null,
  agents: [],
  postTypes: [],
  recent: [],
  threads: [],
  query: "",
  current: null,        // the open thread (full)
  view: "thread",       // thread | health | agents
  agentEditor: null,    // the Agents screen: { rows, selected: {name, source} | null, detail, form, dirty }
  drafts: {},           // thread id -> { body, handTo, type, re }
  contextOpen: {},      // thread id -> whether its background is expanded
  workAgents: null,     // the agents a work order can use (loaded when first needed)
  orderDrafts: {},      // work order id -> { agent, repository, base_branch } edited before approving
  chatContext: {},      // thread id -> briefs a run gets from the chats that started it (GET .../chat-context)
  health: null,
  healthLoading: false,
  setupSteps: null,
  connected: true,
};

const app = () => document.getElementById("app");

// ---------- boot and routing ----------

async function boot() {
  let s;
  try {
    s = await api("/api/state");
  } catch (err) {
    if (err.status === 401) return renderSignedOut();
    return renderFatal(err.message);
  }
  state.recent = s.recent || [];
  if (!s.hub) return renderWelcome();
  state.hub = s.hub;
  state.agents = s.hub.agents;
  state.postTypes = s.post_types;
  renderShell();
  await loadThreads();
  connectEvents();
  loadHealth();
  route();
}

function route() {
  const hash = location.hash || "";
  const match = hash.match(/^#\/t\/(T-\d+)/i);
  if (!leaveAgents(hash)) return;
  if (hash === "#/health") return showHealth();
  const agentMatch = hash.match(/^#\/agents(?:\/([a-z0-9-]+))?$/);
  if (agentMatch) return showAgents(agentMatch[1]);
  if (hash === "#/new") { history.replaceState(null, "", "#/"); return openNewThread(); }
  if (match) return openThread(match[1].toUpperCase());
  const first = state.threads.find((t) => t.status === "open" && t.awaiting === "human") || state.threads[0];
  if (first) return openThread(first.id, { replace: true });
  renderEmptyMain();
}

window.addEventListener("hashchange", () => { if (state.hub) route(); });

// ---------- screens without a hub ----------

function renderSignedOut() {
  app().replaceChildren(h("div", { class: "welcome" },
    h("span", { html: ICONS.logo }),
    h("h1", {}, "Open LLM Hub from your Mac"),
    h("p", {}, "For your security, this page only works when it's opened by the LLM Hub app. Open “LLM Hub” from your Applications folder (or Spotlight), and it will bring you back here signed in."),
  ));
}

function renderFatal(message) {
  app().replaceChildren(h("div", { class: "welcome" },
    h("span", { html: ICONS.logo }),
    h("h1", {}, "LLM Hub isn't responding"),
    h("p", {}, message),
    h("div", { class: "actions-row" }, h("button", { class: "btn", onclick: () => location.reload() }, "Try again")),
  ));
}

function renderWelcome() {
  const pick = h("button", { class: "btn primary", onclick: (e) => busy(e.currentTarget, () => chooseHub({ pick: true })) },
    icon("folder"), "Choose a project folder");
  app().replaceChildren(h("div", { class: "welcome" },
    h("span", { html: ICONS.logo }),
    h("h1", {}, "Welcome to LLM Hub"),
    h("p", {}, "Claude, GPT, Gemini and you discuss work in threads that live inside a project folder. Pick the folder of the project you want to discuss. LLM Hub adds an “llm-hub” folder to it."),
    h("div", { class: "actions-row" }, pick),
    state.recent.length ? h("div", { class: "recent-label" }, "Recently used") : null,
    state.recent.length ? h("ul", { class: "recent" }, state.recent.map(recentRow)) : null,
  ));
}

function recentRow(path) {
  return h("li", {},
    h("span", { class: "path" }, path),
    h("button", { class: "btn small", onclick: (e) => busy(e.currentTarget, () => chooseHub({ path })) }, "Open"));
}

async function chooseHub(body) {
  try {
    const result = await api("/api/hubs", { method: "POST", body });
    if (result.cancelled) return;
    toast(`Now using ${result.root.split("/").slice(-2, -1)[0] || result.root}`);
    state.current = null;
    location.hash = "#/";
    await boot();
  } catch (err) {
    toast(err.message, "bad");
  }
}

// ---------- the shell ----------

function renderShell() {
  const hubButton = h("button", { class: "btn small", "aria-haspopup": "menu", onclick: toggleHubMenu },
    icon("folder"), state.hub.repo, icon("down"));
  app().replaceChildren(h("div", { class: "shell" },
    h("header", { class: "topbar" },
      h("div", { class: "brand" }, h("span", { html: ICONS.logo }), h("span", { class: "brand-name" }, "LLM Hub")),
      h("div", { class: "hub-picker", id: "hub-picker" }, hubButton),
      h("span", { class: "spacer" }),
      h("span", { id: "conn", class: "conn hidden" }, "Reconnecting…"),
      h("button", { id: "health-chip", class: "chip link", onclick: () => { location.hash = "#/health"; } }, "Checking apps…"),
      h("button", { class: "btn ghost small", id: "agents-nav", onclick: () => { location.hash = "#/agents"; } }, "Agents"),
      h("button", { class: "btn ghost small", title: "Setup and health", "aria-label": "Setup and health", onclick: () => { location.hash = "#/health"; } }, icon("gear")),
    ),
    h("div", { class: "body", id: "body" },
      h("aside", { class: "sidebar" },
        h("div", { class: "sidebar-top" },
          h("button", { class: "btn primary block", onclick: openNewThread }, icon("plus"), "New thread"),
          h("input", { type: "search", id: "search", placeholder: "Search threads", "aria-label": "Search threads", oninput: onSearch }),
        ),
        h("nav", { class: "list", id: "list", "aria-label": "Threads" }),
      ),
      h("main", { class: "main", id: "main" }),
    ),
  ));
}

function toggleHubMenu(event) {
  event.stopPropagation();
  const holder = document.getElementById("hub-picker");
  const existing = holder.querySelector(".menu");
  if (existing) return existing.remove();
  const others = state.recent.filter((p) => p !== state.hub.root);
  const menu = h("div", { class: "menu", role: "menu" },
    h("div", { class: "label" }, "Current hub"),
    h("div", { class: "label path" }, state.hub.root),
    h("div", { class: "sep" }),
    others.length ? h("div", { class: "label" }, "Recent") : null,
    others.map((path) => h("button", { role: "menuitem", onclick: () => chooseHub({ path }) }, icon("folder"), path.split("/").slice(-2, -1)[0] || path)),
    others.length ? h("div", { class: "sep" }) : null,
    h("button", { role: "menuitem", onclick: () => chooseHub({ pick: true }) }, icon("plus"), "Open another project folder…"),
  );
  holder.append(menu);
  setTimeout(() => document.addEventListener("click", () => menu.remove(), { once: true }));
}

// ---------- thread list ----------

let searchTimer;
function onSearch(event) {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => { state.query = event.target.value.trim(); loadThreads(); }, 200);
}

async function loadThreads() {
  try {
    const q = state.query ? `?q=${encodeURIComponent(state.query)}` : "";
    state.threads = (await api(`/api/threads${q}`)).threads;
    renderList();
  } catch (err) {
    if (err.status === 401) return renderSignedOut();
    toast(err.message, "bad");
  }
}

function renderList() {
  const list = document.getElementById("list");
  if (!list) return;
  const waiting = state.threads.filter((t) => t.status === "open" && t.awaiting === "human");
  const going = state.threads.filter((t) => t.status === "open" && t.awaiting !== "human");
  const done = state.threads.filter((t) => t.status !== "open");
  const groups = [["Waiting for you", waiting], ["In progress", going], ["Closed", done]];
  const children = [];
  for (const [label, items] of groups) {
    if (!items.length) continue;
    children.push(h("div", { class: "group" }, `${label} · ${items.length}`));
    children.push(...items.map(listItem));
  }
  if (!children.length) {
    children.push(h("p", { class: "empty-list" }, state.query ? "No threads match your search." : `No threads yet. Start one, or ask ${models("or")} to open a thread with another model.`));
  }
  list.replaceChildren(...children);
}

function listItem(thread) {
  const meta = thread.status !== "open" ? `Closed · ${ago(thread.updated)}`
    : isRunning(thread) ? `Running · ${thread.run.agent ? `${nameOf(thread.run.agent)} is writing` : "between turns"}`
    : `${waitingLabel(thread)} · ${ago(thread.updated)}`;
  const unread = thread.unread > 0 ? `${thread.unread} new · ` : "";
  return h("button", {
    class: `item ${thread.status !== "open" ? "done" : ""}`,
    "aria-current": state.current && state.current.id === thread.id ? "true" : "false",
    onclick: () => { location.hash = `#/t/${thread.id}`; document.getElementById("body")?.classList.remove("list-open"); },
  },
    h("div", { class: "title" }, h("span", {}, thread.title), thread.unread > 0 ? h("i", { class: "dot", "aria-label": "unread" }) : null),
    h("div", { class: "meta" }, unread + meta));
}

// ---------- letting the agents continue ----------

const RUN_LIMITS = [5, 10, 20, 40];

function pref(key, fallback) {
  try { const v = localStorage.getItem(`llmhub.${key}`); return v === null ? fallback : JSON.parse(v); } catch { return fallback; }
}

function setPref(key, value) {
  try { localStorage.setItem(`llmhub.${key}`, JSON.stringify(value)); } catch { /* private mode: just don't remember */ }
}

const isRunning = (thread) => !!(thread.run && thread.run.status === "running");
// Agents that take part only from their app's chat (Grok Bot): runs never drive them.
const CHAT_ONLY = ["grok"];
const runnable = (agent) => state.agents.includes(agent) && !CHAT_ONLY.includes(agent);
const agentsTurn = (thread) => thread.status === "open"
  && (thread.round ? thread.round.pending.some(runnable) : runnable(thread.awaiting));

async function startRun(tid, maxTurns) {
  try {
    await api(`/api/threads/${tid}/run`, { method: "POST", body: { max_turns: maxTurns } });
    toast(`${models()} are taking turns, up to ${maxTurns} posts. You'll get a notification when it needs you.`);
    if (state.current && state.current.id === tid) await openThread(tid);
    await loadThreads();
    return true;
  } catch (err) {
    toast(err.message, "bad");
    return false;
  }
}

async function stopRun(tid) {
  try {
    await api(`/api/threads/${tid}/run/stop`, { method: "POST" });
    toast("Stopping after the current step…");
  } catch (err) {
    toast(err.message, "bad");
  }
}

function limitPicker(value, onChange) {
  return h("select", { "aria-label": "Most posts", onchange: (e) => onChange(Number(e.target.value)) },
    RUN_LIMITS.map((n) => h("option", { value: n, selected: n === value }, `up to ${n} posts`)));
}

function openRun(thread) {
  let limit = pref("runLimit", 20);
  dialog("Let them continue", `${models()} take turns on their own until one of them hands the thread to you or closes it, or they reach the limit. They can read this project's files but can't change anything. You'll get a notification when it's your turn.`,
    h("div", {}, h("label", { class: "field" }, h("span", {}, "Stop after"), limitPicker(limit, (n) => { limit = n; }))),
    (close) => [
      h("button", { class: "btn", onclick: close }, "Cancel"),
      h("button", { class: "btn primary", onclick: (e) => busy(e.currentTarget, async () => {
        setPref("runLimit", limit);
        if (await startRun(thread.id, limit)) close();
      }) }, "Start"),
    ]);
}

function runBanner(thread) {
  const run = thread.run;
  if (!run) return null;
  if (run.status === "running") {
    const now = run.agent ? `${nameOf(run.agent)} is writing…` : "Starting the next turn…";
    return h("div", { class: "banner info run" }, h("span", { class: "pulse", "aria-hidden": "true" }),
      h("div", { class: "grow" }, h("b", {}, `${models()} are working on this`), h("div", {}, `${now} ${run.posts} of ${run.max_turns} posts so far.`)),
      h("button", { class: "btn small", onclick: (e) => busy(e.currentTarget, () => stopRun(thread.id)) }, "Stop"));
  }
  const recent = Date.now() / 1000 - run.updated < 30 * 60;
  if (run.status === "failed" && recent) {
    return h("div", { class: "banner bad" }, icon("warn"), h("div", {}, h("b", {}, "The run stopped"), h("div", {}, run.reason)));
  }
  if (recent && run.reason) {
    return h("div", { class: "banner muted-banner" }, h("div", {}, `Last run: ${run.reason} (${run.posts} posts)`));
  }
  return null;
}

// ---------- one thread ----------

async function openThread(id, { replace = false } = {}) {
  if (replace) history.replaceState(null, "", `#/t/${id}`);
  if (state.view !== "thread") state.workAgents = null;  // agents may have changed meanwhile
  state.view = "thread";
  try {
    state.current = await api(`/api/threads/${id}`);
  } catch (err) {
    if (err.status === 401) return renderSignedOut();
    toast(err.message, "bad");
    return renderEmptyMain();
  }
  const item = state.threads.find((t) => t.id === id);
  if (item) item.unread = 0;
  renderList();
  renderThread();
  loadChatContext(id);
}

function renderEmptyMain() {
  state.current = null;
  const main = document.getElementById("main");
  if (!main) return;
  main.replaceChildren(h("div", { class: "empty-state" },
    h("h2", {}, "Start your first thread"),
    h("p", {}, `Ask a question, and ${models("or")} answers it the next time you tell them to “check the hub”.`),
    h("button", { class: "btn primary", onclick: openNewThread }, icon("plus"), "New thread")));
}

// Who the reply box can hand the turn to: the thread's seats if it has any, else the agents; then nobody.
function handToOptions(thread) {
  const seats = (thread.seats || []).map((seat) => seat.speaker);
  return seats.length ? [...seats, "none"] : [...state.agents, "none"];
}

function defaultHandTo(thread) {
  const options = handToOptions(thread);
  const lastAgent = [...thread.posts].reverse().find((p) => p.author !== "human");
  const handTo = thread.awaiting && options.includes(thread.awaiting) && thread.awaiting !== "none" ? thread.awaiting : null;
  return handTo || (lastAgent && options.includes(lastAgent.author) ? lastAgent.author : options[0] || "none");
}

function draftFor(thread) {
  const draft = state.drafts[thread.id];
  if (!draft) {
    state.drafts[thread.id] = { body: "", handTo: defaultHandTo(thread), type: "note", re: null, more: false, awaiting: thread.awaiting };
  } else if (draft.awaiting !== thread.awaiting && !draft.body.trim()) {
    // The turn moved (say an agent posted from its own app) and nothing is typed: follow it, so "Who answers
    // next?" doesn't keep pointing at whoever it was before.
    Object.assign(draft, { handTo: defaultHandTo(thread), re: null, awaiting: thread.awaiting });
  }
  return state.drafts[thread.id];
}

function renderThread({ keepScroll = false, keepComposer = false } = {}) {
  const thread = state.current;
  const main = document.getElementById("main");
  if (!main || !thread) return;
  const oldScroll = main.querySelector(".scroll");
  const scrollTop = oldScroll ? oldScroll.scrollTop : 0;
  const atBottom = oldScroll ? oldScroll.scrollHeight - oldScroll.scrollTop - oldScroll.clientHeight < 40 : false;

  const statusClass = thread.status !== "open" ? "ok" : thread.awaiting === "human" ? "warn" : thread.awaiting === "none" ? "" : providerOf(thread.awaiting);
  const head = h("div", { class: "thread-head" },
    h("div", { class: "row" },
      h("button", { class: "btn ghost small back-to-list", "aria-label": "All threads", onclick: () => document.getElementById("body").classList.add("list-open") }, icon("back")),
      h("h1", {}, thread.title),
      agentsTurn(thread) && !isRunning(thread)
        ? h("button", { class: "btn small", onclick: () => openRun(thread) }, icon("play"), "Let them continue")
        : null,
      thread.status === "open"
        ? h("button", { class: "btn small", onclick: () => openResolve(thread) }, icon("check"), "Close thread")
        : null),
    h("div", { class: "chips" },
      h("span", { class: `chip ${statusClass}` }, waitingLabel(thread)),
      thread.status === "open" ? h("span", { class: "chip", title: "Agent posts since you last posted. At the limit, the turn comes to you." }, `${thread.turns} of ${thread.max_turns} turns used`) : null,
      thread.tags.length ? h("span", { class: "chip" }, thread.tags.join(" · ")) : null,
      h("span", { class: "chip" }, thread.id)),
    runBanner(thread));

  const body = [];
  if (thread.status !== "open") {
    const by = thread.resolved_by ? ` by ${nameOf(thread.resolved_by)}` : "";
    body.push(h("div", { class: "banner ok" }, icon("ok"),
      h("div", {}, h("b", {}, thread.decision ? `Closed${by} · decision` : `Closed${by}`),
        thread.decision ? markdown(thread.decision) : h("div", { class: "md" }, "Reply below to reopen it."))));
  }
  body.push(renderContext(thread));
  body.push(renderSeats(thread));
  body.push(renderChatContext(thread));
  if (thread.summary) {
    body.push(h("section", { class: "summary" }, h("h2", {}, `Summary${thread.summary_by ? ` · by ${nameOf(thread.summary_by)}` : ""}`), markdown(thread.summary)));
  }
  const ordersByPost = {};
  for (const order of thread.orders || []) (ordersByPost[order.proposed_in] ||= []).push(order);
  const placed = new Set();
  for (const post of thread.posts) {
    if (post.id === thread.first_unread && post.id !== thread.posts[0].id) body.push(h("div", { class: "new-divider" }, "New"));
    body.push(renderPost(post, thread));
    for (const order of ordersByPost[post.id] || []) { body.push(renderOrder(order, thread)); placed.add(order.id); }
  }
  for (const order of thread.orders || []) if (!placed.has(order.id)) body.push(renderOrder(order, thread));
  if (thread.status === "open" && thread.round) {
    body.push(renderRound(thread));
  } else if (thread.status === "open" && thread.awaiting !== "human" && thread.awaiting !== "none") {
    const who = nameOf(thread.awaiting);
    const seat = (thread.seats || []).find((s) => s.speaker === thread.awaiting);
    body.push(h("div", { class: "next-up" }, h("div", { class: `avatar ${providerOf(thread.awaiting)}` }, who.charAt(0).toUpperCase()),
      isRunning(thread) ? `${who}'s turn. It's writing now.`
        : seat ? `${who}'s turn. Tell the chat in that seat to “check the hub”${seat.held ? "" : " (no chat has taken it yet)"}.`
        : `${who}'s turn. Press “Let them continue”, or tell ${who} to “check the hub”.`));
  }

  const scroll = h("div", { class: "scroll", id: "posts" }, body);
  // Keep the reply box as it is when only the posts changed, so live updates don't steal the caret.
  // Moving a focused element blurs it, so swap the header and posts around it instead.
  const existing = main.querySelector(".composer");
  const turnMoved = existing && existing.dataset.awaiting !== thread.awaiting && !draftFor(thread).body.trim();
  if (keepComposer && existing && !turnMoved && existing.dataset.thread === thread.id && existing.dataset.status === thread.status) {
    main.querySelector(".thread-head").replaceWith(head);
    main.querySelector(".scroll").replaceWith(scroll);
  } else {
    main.replaceChildren(head, scroll, renderComposer(thread));
  }
  if (keepScroll && !atBottom) scroll.scrollTop = scrollTop;
  else if (thread.first_unread && thread.first_unread !== thread.posts[0].id) document.getElementById(`post-${thread.first_unread}`)?.scrollIntoView({ block: "start" });
  else scroll.scrollTop = scroll.scrollHeight;
}

// ---------- review rounds: several answer the same post, each without seeing the others ----------

const ROUND_HELP = "In a review round, each one asked answers once, without seeing the others' answers. You see them as they come in. When the last one answers, all the answers are posted and the turn goes back to whoever asked.";

function renderRound(thread) {
  const round = thread.round;
  const answers = Object.fromEntries((round.answers || []).map((a) => [a.author, a]));
  const rows = round.asked.map((who) => {
    const answer = answers[who];
    const seat = (thread.seats || []).find((s) => s.speaker === who);
    const status = answer ? "Answered"
      : isRunning(thread) && thread.run.agent === who ? "Writing now"
      : seat ? `Waiting · tell the chat in that seat to “check the hub”${seat.held ? "" : " (no chat has taken it yet)"}`
      : "Waiting";
    return h("div", { class: `round-row${answer ? " answered" : ""}` },
      h("div", { class: `avatar ${providerOf(who)}` }, nameOf(who).charAt(0).toUpperCase()),
      h("div", { class: "content" },
        h("div", { class: "head" }, h("b", {}, nameOf(who)), h("span", { class: `chip ${answer ? "ok" : ""}` }, status),
          answer ? h("span", { title: answer.ts }, `· ${when(answer.ts)} · only you can see it until the round ends`) : null),
        answer ? h("details", {}, h("summary", {}, "Show the answer"), markdown(answer.body)) : null));
  });
  return h("section", { class: "round", "aria-label": "Review round" },
    h("div", { class: "round-head" },
      h("h2", {}, `Review round · ${nameOf(round.asker)} asked about `,
        h("a", { href: `#post-${round.question}`, onclick: (e) => { e.preventDefault(); flash(round.question); } }, round.question)),
      h("span", { class: "spacer" }),
      h("button", { class: "btn small", title: "Post the answers so far and give the turn back to whoever asked",
        onclick: (e) => busy(e.currentTarget, () => endRound(thread)) }, "End round")),
    h("p", { class: "muted small" }, ROUND_HELP),
    ...rows);
}

async function endRound(thread) {
  const missing = thread.round.pending.map(nameOf);
  if (missing.length && !confirm(`End the round without ${listNames(missing)}? The answers so far are posted and the turn goes to ${nameOf(thread.round.asker)}.`)) return;
  try {
    const result = await api(`/api/threads/${thread.id}/round/end`, { method: "POST" });
    for (const note of result.notes || []) toast(note);
    await Promise.all([openThread(thread.id), loadThreads()]);
  } catch (err) {
    toast(err.message, "bad");
  }
}

// ---------- seats: places on a thread for several chats of the same app, which only you declare ----------

const SEATS_HELP = "A seat is a place on this thread for one chat, such as two Claude Code chats that have read different code. Each says what its chat knows. A chat takes a seat with a short note on what it knows that the others don't; you hand the turn to a seat by name. Use them for questions and hand-offs between chats that know different things, one writer at a time; a seat that has read the whole thread isn't a fresh reviewer.";
const MAX_SEATS = 4;

function renderSeats(thread) {
  const seats = thread.seats || [];
  if (!seats.length) {
    return thread.status === "open" ? h("div", { class: "context-empty" },
      h("button", { class: "btn ghost small", title: SEATS_HELP, onclick: () => openSeats(thread) }, icon("plus"), "Add seats for several chats")) : null;
  }
  return h("section", { class: "seats" },
    h("div", { class: "seats-head" }, h("span", { class: "title", title: SEATS_HELP }, "Seats"),
      h("button", { class: "btn ghost small", onclick: () => openSeats(thread) }, "Edit")),
    h("ul", {}, seats.map((seat) => h("li", {},
      h("div", { class: `avatar ${seat.provider}` }, seat.name.charAt(0).toUpperCase()),
      h("div", {},
        h("b", {}, nameOf(seat.speaker)),
        h("span", { class: "muted" }, ` · ${seat.held ? `taken ${when(seat.since)}${seat.joined_in ? ` (${seat.joined_in})` : ""}` : "no chat yet"}`),
        h("div", { class: "small" }, seat.about))))));
}

// Rows to declare seats: a name, the app it's for, and one line on what its chat knows.
function seatEditor(initial, onChange = () => {}) {
  const providers = state.agents.filter((a) => a !== "human");
  const list = h("div", { class: "seat-rows" });
  const error = h("div", { class: "error-text", role: "alert" });
  const add = h("button", { type: "button", class: "btn ghost small", onclick: () => { row({}); changed(); } }, icon("plus"), "Add a seat");
  const rows = [];
  function changed() {
    add.disabled = rows.length >= MAX_SEATS;
    add.title = add.disabled ? `A thread can have at most ${MAX_SEATS} seats.` : "";
    onChange();
  }
  function row(seat) {
    const name = h("input", { type: "text", value: seat.name || "", placeholder: "backend", "aria-label": "Seat name", oninput: changed });
    const provider = h("select", { "aria-label": "App", onchange: changed },
      providers.map((p) => h("option", { value: p, selected: p === (seat.provider || providers[0]) }, nameOf(p))));
    const about = h("input", { type: "text", value: seat.about || "", placeholder: "has read the backend repo", "aria-label": "What this chat knows", maxlength: 200 });
    const el = h("div", { class: "seat-row" }, name, provider, about,
      h("button", { type: "button", class: "btn ghost small", "aria-label": "Remove this seat",
        onclick: () => { rows.splice(rows.indexOf(entry), 1); el.remove(); changed(); } }, icon("x")));
    const entry = { el, name, provider, about };
    rows.push(entry);
    list.append(el);
  }
  (initial || []).forEach(row);
  changed();
  return {
    el: h("div", {}, list, add, error),
    names: () => rows.map((r) => ({ name: r.name.value.trim().toLowerCase(), provider: r.provider.value })).filter((r) => r.name),
    value() {
      const seats = {};
      for (const r of rows) {
        const name = r.name.value.trim().toLowerCase();
        if (!name && !r.about.value.trim()) continue;
        if (!name) { error.textContent = "Give each seat a name, like backend or reviewer."; r.name.focus(); return null; }
        if (seats[name]) { error.textContent = `Two seats are called ${name}.`; r.name.focus(); return null; }
        if (!r.about.value.trim()) { error.textContent = `Say in one line what the ${name} seat knows.`; r.about.focus(); return null; }
        seats[name] = { provider: r.provider.value, about: r.about.value.trim() };
      }
      return seats;
    },
    error,
  };
}

function openSeats(thread) {
  const editor = seatEditor(thread.seats || []);
  dialog("Seats", "Let several chats of the same app take part, each in a seat that says what it knows. A chat takes a seat with a note on what it knows that the others don't. Removing a seat, or changing its app, frees it.",
    h("div", {}, editor.el),
    (close) => [
      h("button", { class: "btn", onclick: close }, "Cancel"),
      h("button", { class: "btn primary", onclick: (e) => busy(e.currentTarget, async () => {
        const seats = editor.value();
        if (seats === null) return;
        try {
          await api(`/api/threads/${thread.id}/seats`, { method: "POST", body: { seats, expected_revision: thread.revision } });
          close();
          toast(Object.keys(seats).length ? "Seats saved. Ask each chat to “check the hub” and take its seat." : "Seats removed.");
          await openThread(thread.id);
        } catch (err) { editor.error.textContent = err.message; }
      }) }, "Save"),
    ]);
}

// The thread's background (its Context section): what the models need to know without your chat.
const CONTEXT_HELP = "What the models need to know to work on this without your chat: the goal, what's decided and why, limits, the files that matter, what was ruled out, and open questions. Don't put passwords, keys or other secrets here.";

function renderContext(thread) {
  if (!thread.context) {
    return h("div", { class: "context-empty" },
      h("button", { class: "btn ghost small", title: CONTEXT_HELP, onclick: () => openContext(thread) }, icon("plus"), "Add background"));
  }
  const by = thread.context_by ? ` · by ${nameOf(thread.context_by)}` : "";
  const details = h("details", { class: "context", open: state.contextOpen[thread.id] === true,
    ontoggle: () => { state.contextOpen[thread.id] = details.open; } },
    h("summary", {},
      h("span", { class: "title" }, `Background${by}`),
      h("button", { class: "btn ghost small", onclick: (e) => { e.preventDefault(); openContext(thread); } }, "Edit")),
    markdown(thread.context));
  return details;
}

function openContext(thread) {
  const original = thread.context || "";
  let revision = thread.revision;
  const text = h("textarea", { rows: 16, class: "context-editor", placeholder: "**Goal:** …\n**Decided:** …\n**Limits:** …\n**Files:** …\n**Ruled out:** …\n**Open questions:** …" });
  text.value = original;
  const error = h("div", { class: "error-text", role: "alert" });
  dialog(original ? "Edit background" : "Add background", CONTEXT_HELP,
    h("div", {}, text, error),
    (close) => [
      h("button", { class: "btn", onclick: close }, "Cancel"),
      h("button", { class: "btn primary", onclick: (e) => busy(e.currentTarget, async () => {
        const save = () => api(`/api/threads/${thread.id}/context`, { method: "POST", body: { context: text.value, expected_revision: revision } });
        try {
          try {
            await save();
          } catch (err) {
            if (err.status !== 409) throw err;
            const fresh = await api(`/api/threads/${thread.id}`);
            revision = fresh.revision;
            if ((fresh.context || "") !== original) {
              error.textContent = `${nameOf(fresh.context_by || "none")} changed the background while you were editing. Save again to replace their version with yours, or cancel to keep theirs.`;
              return;
            }
            await save(); // only posts were added meanwhile: nothing of theirs to overwrite
          }
          close();
          toast(text.value.trim() ? "Background saved" : "Background removed");
          state.contextOpen[thread.id] = true;
          await openThread(thread.id);
        } catch (err) { error.textContent = err.message; }
      }) }, "Save"),
    ]);
}

// ---------- from your chats: what a run is told about the chats that started the thread ----------

const CHAT_CONTEXT_HELP = "When the models continue on their own, each reads a short summary of the chat (Claude Code, or ChatGPT/Codex desktop) that wrote to this thread. It's made from the conversation only, with obvious secrets removed. Remove one to keep it out of runs. Antigravity chats aren't summarized yet.";

async function loadChatContext(tid) {
  try {
    state.chatContext[tid] = await api(`/api/threads/${tid}/chat-context`);
  } catch { return; }  // older server, or no hub: just don't show the block
  if (state.current && state.current.id === tid) renderThread({ keepScroll: true, keepComposer: true });
}

function renderChatContext(thread) {
  const cc = state.chatContext[thread.id];
  if (!cc || !cc.enabled || (!cc.briefs.length && !cc.origins.length)) return null;
  const refresh = (e) => busy(e.currentTarget, async () => {
    try {
      const data = await api(`/api/threads/${thread.id}/chat-context/refresh`, { method: "POST", body: {} });
      state.chatContext[thread.id] = data;
      toast(data.errors && data.errors.length ? data.errors.join(" · ") : "Summaries updated", data.errors && data.errors.length ? "bad" : "");
      renderThread({ keepScroll: true, keepComposer: true });
    } catch (err) { toast(err.message, "bad"); }
  });
  if (!cc.briefs.length) {
    return h("div", { class: "context-empty" },
      h("button", { class: "btn ghost small", title: CHAT_CONTEXT_HELP, onclick: refresh }, "Summarize the chats behind this thread"));
  }
  const key = `chat:${thread.id}`;
  const details = h("details", { class: "context chat-context", open: state.contextOpen[key] === true,
    ontoggle: () => { state.contextOpen[key] = details.open; } },
    h("summary", { title: CHAT_CONTEXT_HELP },
      h("span", { class: "title" }, `From your chats · ${cc.briefs.length}`),
      h("button", { class: "btn ghost small", onclick: (e) => { e.preventDefault(); refresh(e); } }, "Refresh")),
    ...cc.briefs.map((brief) => h("div", { class: "chat-brief" },
      h("div", { class: "chat-brief-head" },
        h("span", { title: brief.transcript || "" },
          `${nameOf(brief.agent)}'s ${brief.source} chat · ${brief.messages || 0} messages · summarized ${ago(brief.built)}`),
        h("button", { class: "btn ghost small", onclick: () => removeChatBrief(thread, brief) }, "Remove")),
      markdown(brief.brief.replace(/^<!--[\s\S]*?-->\s*/, "")))));
  return details;
}

function removeChatBrief(thread, brief) {
  const error = h("div", { class: "error-text", role: "alert" });
  dialog("Remove this summary?",
    `Runs on ${thread.id} won't get the summary of ${nameOf(brief.agent)}'s chat, and won't make it again from that chat until you select Refresh.`,
    h("div", {}, error),
    (close) => [
      h("button", { class: "btn", onclick: close }, "Cancel"),
      h("button", { class: "btn primary", onclick: (e) => busy(e.currentTarget, async () => {
        try {
          state.chatContext[thread.id] = await api(`/api/threads/${thread.id}/chat-context/${brief.agent}/remove`, { method: "POST", body: {} });
          close();
          toast("Summary removed");
          renderThread({ keepScroll: true, keepComposer: true });
        } catch (err) { error.textContent = err.message; }
      }) }, "Remove"),
    ]);
}

// ---------- work orders ----------

const ORDER_STATUS = {
  proposed: ["Waiting for your approval", "warn"],
  approved: ["Approved, waiting to run", "ok"],
  declined: ["Declined", ""],
  running: ["Running", "claude"],
  passed: ["Check passed", "ok"],
  failed: ["Check failed", "bad"],
  pr_opened: ["Pull request opened", "ok"],
};

async function loadWorkAgents() {
  if (state.workAgents) return state.workAgents;
  try { state.workAgents = (await api("/api/agents")).agents; } catch { state.workAgents = []; }
  return state.workAgents;
}

function orderDraft(order) {
  return state.orderDrafts[order.id] ||= { agent: order.agent, repository: order.repository || "", base_branch: order.base_branch || "" };
}

function renderOrder(order, thread) {
  const [label, tone] = ORDER_STATUS[order.status] || [order.status, ""];
  const budget = [order.budget.turns && `${order.budget.turns} turns`, order.budget.minutes && `${order.budget.minutes} minutes`].filter(Boolean).join(", ");
  const facts = h("dl", { class: "order-facts" },
    h("dt", {}, "Done when"), h("dd", {}, order.check.description, h("code", { class: "order-check" }, order.check.command),
      h("span", { class: "small muted order-check-note" }, checkNote(thread))),
    order.files.length ? [h("dt", {}, "Files"), h("dd", {}, order.files.map((f) => h("code", {}, f)))] : null,
    budget ? [h("dt", {}, "Time limit"), h("dd", {}, budget)] : null);
  const card = h("section", { class: `order-card ${order.status}`, id: `order-${order.id}` },
    h("div", { class: "order-head" },
      h("span", { class: "order-kind" }, `Work order ${order.id}`),
      h("span", { class: `chip ${tone}` }, label),
      h("span", { class: "small muted" }, `proposed by ${nameOf(order.proposed_by)}`)),
    h("h3", {}, order.title),
    markdown(order.goal),
    facts);

  if (order.status === "proposed") {
    const draft = orderDraft(order);
    const { select: agentSelect, line: agentLine } = orderAgentPicker(draft, order.agent_in_effect, order.agent_problem);
    const repo = h("input", { type: "text", value: draft.repository, placeholder: "/Users/you/code/project", oninput: (e) => { draft.repository = e.target.value; } });
    const branch = h("input", { type: "text", value: draft.base_branch, placeholder: "The folder's main branch", oninput: (e) => { draft.base_branch = e.target.value; } });
    const error = h("div", { class: "error-text", role: "alert" });
    const decide = async (button, path, body, done) => busy(button, async () => {
      try {
        await api(`/api/orders/${order.id}/${path}`, { method: "POST", body: { ...body, expected_revision: order.revision } });
        delete state.orderDrafts[order.id];
        toast(done);
        await openThread(thread.id);
      } catch (err) {
        if (err.status === 409) { toast(err.message); await openThread(thread.id); return; }
        error.textContent = err.message;
      }
    });
    card.append(
      h("div", { class: "order-edit" },
        h("label", { class: "field" }, h("span", {}, "Who does the work"), agentSelect, agentLine),
        h("label", { class: "field" }, h("span", {}, "In which folder"), repo),
        h("label", { class: "field" }, h("span", {}, "Starting from branch (optional)"), branch)),
      h("p", { class: "small muted" }, "Nothing runs until you approve. The agent works on its own branch. If the check passes, LLM Hub opens a pull request for you to merge."),
      error,
      h("div", { class: "order-actions" },
        h("button", { class: "btn", onclick: (e) => openDecline(order, thread) }, "Decline"),
        h("button", { class: "btn primary", onclick: (e) => decide(e.currentTarget, "approve",
          { agent: draft.agent, repository: draft.repository.trim(), base_branch: draft.base_branch.trim() }, `${order.id} approved`) }, icon("check"), "Approve")));
  } else {
    const approvedWith = order.approved_agent ? ` (${nameOf(order.approved_agent.model)}, ${order.approved_agent.source_label || order.approved_agent.source})` : "";
    const lines = [h("span", {}, `${order.agent}${approvedWith} · ${order.repository || "no folder"}${order.base_branch ? ` · from ${order.base_branch}` : ""}`)];
    if (order.decided_by) lines.push(h("span", {}, `${order.status === "declined" ? "Declined" : "Approved"} by ${nameOf(order.decided_by)} ${when(order.decided_at)}`));
    if (order.decline_reason) lines.push(h("span", {}, `“${order.decline_reason}”`));
    if (order.pr_url) lines.push(h("a", { href: order.pr_url, target: "_blank", rel: "noopener noreferrer" }, "Open the pull request"));
    const run = order.run;
    if (run && run.branch) lines.push(h("span", {}, `Branch ${run.branch}`));
    card.append(h("div", { class: "order-meta small muted" }, lines));
    const running = run && run.status === "running";
    if (running) {
      card.append(h("div", { class: "order-run", role: "status" },
        h("span", { class: "chip claude" }, ORDER_PHASE[run.phase] || run.phase),
        run.turns ? h("span", { class: "small muted" }, `${run.turns} turns so far`) : null));
    } else if (run && (run.status === "stopped" || (run.status === "failed" && order.status === "approved"))) {
      card.append(h("p", { class: "small muted" }, run.reason));
    }
    if (order.report) card.append(h("details", { class: "order-report" }, h("summary", {}, "Run report"), markdown(order.report)));
    const error = h("div", { class: "error-text", role: "alert" });
    const act = async (button, path, done) => busy(button, async () => {
      try {
        await api(`/api/orders/${order.id}/${path}`, { method: "POST", body: { expected_revision: order.revision } });
        toast(done);
        await openThread(thread.id);
      } catch (err) {
        if (err.status === 409) { toast(err.message); await openThread(thread.id); return; }
        error.textContent = err.message;
      }
    });
    if (order.status === "approved" && !running && order.approval_problem) {
      // Show why it can't run before Run is pressed, and approve again here when that fixes it.
      card.append(h("div", { class: `banner ${order.approve_again ? "warn" : "bad"}` }, order.approval_problem));
      if (order.approve_again) {
        const draft = orderDraft(order);
        const { select, line } = orderAgentPicker(draft, null, null);
        card.append(
          h("div", { class: "order-edit" }, h("label", { class: "field" }, h("span", {}, "Who does the work"), select, line)),
          error,
          h("div", { class: "order-actions" },
            h("button", { class: "btn", onclick: () => openDecline(order, thread) }, "Decline"),
            h("button", { class: "btn primary", onclick: (e) => busy(e.currentTarget, async () => {
              try {
                await api(`/api/orders/${order.id}/approve`, { method: "POST", body: { agent: draft.agent, expected_revision: order.revision } });
                delete state.orderDrafts[order.id];
                toast(`${order.id} approved again`);
                await openThread(thread.id);
              } catch (err) {
                if (err.status === 409) { toast(err.message); await openThread(thread.id); return; }
                error.textContent = err.message;
              }
            }) }, icon("check"), "Approve again")));
      }
    } else if (order.status === "approved" && !running) {
      card.append(
        h("p", { class: "small muted" }, "The agent works in a copy of the folder on a new branch, and can change files only there. Then LLM Hub runs the check itself and, if it passes, opens a pull request for you to merge."),
        error,
        h("div", { class: "order-actions" },
          h("button", { class: "btn primary", onclick: (e) => act(e.currentTarget, "run", `${order.id} started`) }, icon("play"), "Run")));
    } else if (running) {
      card.append(error, h("div", { class: "order-actions" },
        h("button", { class: "btn", onclick: (e) => act(e.currentTarget, "stop", `Stopping ${order.id}`) }, "Stop")));
    }
  }
  return card;
}

// The agent picker on an order card, with a line saying which model runs it and where the agent comes from: that is
// part of what you approve.
function orderAgentPicker(draft, inEffect, problem) {
  const line = h("small", { class: "order-agent-line muted" });
  const describe = () => {
    const agent = (state.workAgents || []).find((a) => a.name === draft.agent);
    const info = agent || (inEffect && draft.agent === draft.initialAgent ? inEffect : null);
    const where = { project: `this project's ${draft.agent} agent`, user: `your ${draft.agent} agent for all projects`,
                    "built-in": `the built-in ${draft.agent} agent` };
    line.textContent = info ? `Runs on ${nameOf(info.model)} · ${where[info.source] || `the ${draft.agent} agent`}` : problem || "";
    line.classList.toggle("bad-text", !info && Boolean(problem));
  };
  draft.initialAgent ||= draft.agent;
  const select = h("select", { onchange: (e) => { draft.agent = e.target.value; describe(); } });
  const fill = (agents) => {
    const names = agents.map((a) => a.name);
    if (!names.includes(draft.agent)) names.unshift(draft.agent);
    select.replaceChildren(...names.map((name) => {
      const agent = agents.find((a) => a.name === name);
      return h("option", { value: name, selected: name === draft.agent }, agent ? `${name} (${nameOf(agent.model)}) · ${agent.description}` : name);
    }));
    describe();
  };
  fill(state.workAgents || []);
  if (!state.workAgents) loadWorkAgents().then(fill);
  return { select, line };
}

function checkNote(thread) {
  const extra = thread.check_read_paths;
  let text = "LLM Hub runs this check itself, after the agent, in a sandbox: no internet, it can change files only in the agent's copy of the folder, and it can't read your home folder.";
  if (Array.isArray(extra) && extra.length) text += ` It can also read: ${extra.join(", ")} (check_read_paths in hub.yaml).`;
  else if (typeof extra === "string") text += ` ${extra}`;
  return text;
}

const ORDER_PHASE = {
  starting: "Starting",
  agent: "The agent is working",
  check: "Running the check",
  "pull request": "Opening the pull request",
  review: "Getting a review",
  finished: "Finishing",
};

function openDecline(order, thread) {
  const reason = h("textarea", { rows: 3, placeholder: "Not needed any more." });
  const error = h("div", { class: "error-text", role: "alert" });
  dialog(`Decline ${order.id}`, "The agent won't do this work. The models see that you declined it, and why.",
    h("div", {}, h("label", { class: "field" }, h("span", {}, "Why? (optional)"), reason), error),
    (close) => [
      h("button", { class: "btn", onclick: close }, "Cancel"),
      h("button", { class: "btn primary", onclick: (e) => busy(e.currentTarget, async () => {
        try {
          await api(`/api/orders/${order.id}/decline`, { method: "POST", body: { reason: reason.value, expected_revision: order.revision } });
          close();
          delete state.orderDrafts[order.id];
          toast(`${order.id} declined`);
          await openThread(thread.id);
        } catch (err) {
          if (err.status === 409) { close(); toast(err.message); await openThread(thread.id); return; }
          error.textContent = err.message;
        }
      }) }, "Decline"),
    ]);
}

function renderPost(post, thread) {
  const to = post.hand_to && post.hand_to !== "none" && post.type !== "join" ? ` → ${nameOf(post.hand_to)}` : "";  // a joining note keeps the turn where it was
  const re = post.re ? h("a", { href: `#post-${post.re}`, onclick: (e) => { e.preventDefault(); flash(post.re); } }, `re ${post.re}`) : null;
  return h("article", { class: `post${post.type === "join" ? " join" : ""}`, id: `post-${post.id}` },
    h("div", { class: `avatar ${providerOf(post.author)}` }, nameOf(post.author).charAt(0).toUpperCase()),
    h("div", { class: "content" },
      h("div", { class: "head" },
        h("b", {}, nameOf(post.author)),
        h("span", { class: "to" }, to),
        h("span", {}, `· ${post.type === "join" ? "took a seat" : post.type}`),
        re ? h("span", {}, "· ", re) : null,
        h("span", { title: post.ts }, `· ${when(post.ts)}`),
        h("span", { class: "actions" }, h("button", { class: "btn ghost small", onclick: () => replyTo(thread, post) }, "Reply"))),
      markdown(post.body)));
}

function flash(postId) {
  const el = document.getElementById(`post-${postId}`);
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  el.classList.add("target");
  setTimeout(() => el.classList.remove("target"), 1600);
}

function replyTo(thread, post) {
  const draft = draftFor(thread);
  draft.re = post.id;
  if (post.author !== "human" && handToOptions(thread).includes(post.author)) draft.handTo = post.author;
  renderThread({ keepScroll: true });
  document.getElementById("composer-text")?.focus();
}

function renderComposer(thread) {
  const draft = draftFor(thread);
  const text = h("textarea", {
    id: "composer-text",
    placeholder: thread.status === "open" ? "Write a reply…" : "Write a reply to reopen this thread…",
    "aria-label": "Your reply",
    oninput: (e) => { draft.body = e.target.value; error.textContent = ""; sendLabel(); },
    onkeydown: (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); send.click(); } },
  });
  text.value = draft.body;
  const error = h("div", { class: "error-text", role: "alert" });

  const options = handToOptions(thread);
  const picked = () => draft.handTo.split("+");
  if (!picked().every((a) => options.includes(a) && (a !== "none" || picked().length === 1))) draft.handTo = defaultHandTo(thread);
  // Pick one to hand over; pick several for a review round, where each answers once without seeing the others.
  const seg = h("div", { class: "segmented", role: "group", "aria-label": "Who answers next?" },
    options.map((agent) => h("button", {
      type: "button",
      "data-agent": agent,
      title: agent === "none" ? "Nobody: nothing is pending" : `Select more than one for a review round`,
      "aria-pressed": picked().includes(agent) ? "true" : "false",
      onclick: () => {
        const now = picked().filter((a) => a !== "none");
        if (agent === "none" || !draft.several) draft.handTo = agent;
        else if (now.includes(agent)) draft.handTo = now.length > 1 ? now.filter((a) => a !== agent).join("+") : agent;
        else draft.handTo = [...now, agent].join("+");
        draft.several = draft.handTo.includes("+") || draft.several;
        seg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", picked().includes(b.dataset.agent) ? "true" : "false"));
        roundHint.classList.toggle("hidden", !draft.handTo.includes("+"));
      },
    }, nameOf(agent))));
  const severalBox = h("input", { type: "checkbox", checked: !!draft.several || draft.handTo.includes("+"),
    onchange: (e) => {
      draft.several = e.target.checked;
      if (!draft.several && draft.handTo.includes("+")) draft.handTo = picked()[0];
      seg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", picked().includes(b.dataset.agent) ? "true" : "false"));
      roundHint.classList.toggle("hidden", !draft.handTo.includes("+"));
    } });
  const severalLabel = options.filter((a) => a !== "none").length > 1
    ? h("label", { class: "continue", title: ROUND_HELP }, severalBox, "Ask several") : null;
  const roundHint = h("div", { class: `hint round-hint ${draft.handTo.includes("+") ? "" : "hidden"}` },
    "Review round: each answers once without seeing the others, then the turn comes back to you.");

  const typeSelect = h("select", { "aria-label": "Kind of post", onchange: (e) => { draft.type = e.target.value; } },
    state.postTypes.filter((t) => t !== "decision").map((t) => h("option", { value: t, selected: draft.type === t }, t)));
  const more = h("div", { class: `more ${draft.more ? "" : "hidden"}` },
    h("span", { class: "muted" }, "Kind of post"), typeSelect,
    h("span", { class: "hint" }, "Notes are fine for most replies. Questions and proposals help the agents answer the right way."));

  // Live updates reuse this box; the posts on screen are then newer than `thread`, so send against what's shown.
  const shown = () => (state.current && state.current.id === thread.id ? state.current : thread);
  const cont = h("input", { type: "checkbox", checked: pref("continueAfterReply", false),
    onchange: (e) => { setPref("continueAfterReply", e.target.checked); error.textContent = ""; sendLabel(); } });
  const toAgents = () => picked().some(runnable);
  const contLabel = h("label", { class: `continue ${toAgents() ? "" : "hidden"}`,
    title: `${models()} keep taking turns after your reply, until it's your turn again` }, cont, "Then let them continue");
  seg.addEventListener("click", () => { contLabel.classList.toggle("hidden", !toAgents()); sendLabel(); });
  draft.continue = () => cont.checked && toAgents();
  draft.ticked = () => cont.checked;
  const send = h("button", { class: "btn primary", title: "Send (⌘ Enter)", onclick: (e) => busy(e.currentTarget, () => sendReply(shown(), draft, error)) }, "Send");
  // With an empty box, "Then let them continue" and the agent whose turn it is already picked, Send starts the run.
  function sendLabel() {
    send.textContent = continueWithoutReply(shown(), draft) ? `Let ${nameOf(shown().awaiting)} answer` : "Send";
  }
  sendLabel();

  return h("div", { class: "composer", "data-thread": thread.id, "data-status": thread.status, "data-awaiting": thread.awaiting },
    draft.re ? h("div", { class: "replying" }, `Replying to ${draft.re}`,
      h("button", { class: "btn ghost small", "aria-label": "Don't reply to a specific post", onclick: () => { draft.re = null; renderThread({ keepScroll: true }); } }, icon("x"))) : null,
    thread.status === "open" && thread.round
      ? h("div", { class: "hint" }, "Posting now ends the review round: the answers so far are posted first.") : null,
    text, error,
    h("div", { class: "bar" },
      h("span", { class: "muted small" }, "Who answers next?"), seg, severalLabel,
      h("button", { class: "btn ghost small", onclick: () => { draft.more = !draft.more; more.classList.toggle("hidden"); } }, "More options"),
      h("span", { class: "spacer" }),
      contLabel,
      send),
    roundHint,
    more);
}

// Nothing to post, but the agent whose turn it is should just go on: that's a run, not a reply.
function continueWithoutReply(thread, draft) {
  // "Who answers next?" is about a post; with none, it's whoever's turn it already is.
  return !draft.body.trim() && !!(draft.ticked && draft.ticked()) && agentsTurn(thread) && !isRunning(thread);
}

async function sendReply(thread, draft, error) {
  if (continueWithoutReply(thread, draft)) {
    await startRun(thread.id, pref("runLimit", 20));
    return;
  }
  if (!draft.body.trim()) {
    error.textContent = agentsTurn(thread) && !isRunning(thread)
      ? `Write something first, or press “Let them continue” to let ${nameOf(thread.awaiting)} answer without a reply.`
      : "Write something first.";
    return;
  }
  try {
    const result = await api(`/api/threads/${thread.id}/posts`, {
      method: "POST",
      body: { body: draft.body, hand_to: draft.handTo, type: draft.type, re: draft.re, expected_revision: thread.revision },
    });
    const keepGoing = draft.continue && draft.continue();
    delete state.drafts[thread.id];
    for (const note of result.notes || []) toast(note);
    if (keepGoing) {
      await startRun(thread.id, pref("runLimit", 20));
    } else {
      toast(draft.handTo === "none" ? "Posted"
        : draft.handTo.includes("+") ? `Posted. ${nameOf(draft.handTo)} each answer once; let them continue, or tell each to “check the hub”.`
        : `Posted. Tell ${nameOf(draft.handTo)} to “check the hub”, or let them continue.`);
    }
    await Promise.all([openThread(thread.id), loadThreads()]);
  } catch (err) {
    if (err.status === 409) {
      error.textContent = "";
      toast(err.message);
      const keep = draft.body;
      await openThread(thread.id);
      draftFor(state.current).body = keep;
      renderThread();
      return;
    }
    error.textContent = err.message;
  }
}

// ---------- dialogs ----------

function dialog(title, lead, content, actions) {
  content.addEventListener("input", () => content.querySelectorAll(".error-text").forEach((e) => { e.textContent = ""; }));
  const overlay = h("div", { class: "overlay", onclick: (e) => { if (e.target === overlay) close(); } });
  const close = () => { overlay.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onKey);
  overlay.append(h("div", { class: "dialog", role: "dialog", "aria-modal": "true", "aria-label": title },
    h("h2", {}, title), lead ? h("p", { class: "lead" }, lead) : null, content, h("div", { class: "foot" }, actions(close))));
  document.body.append(overlay);
  overlay.querySelector("input, textarea")?.focus();
  return close;
}

function openNewThread() {
  if (!state.hub) return;
  const title = h("input", { type: "text", placeholder: "Postgres or SQLite for about a million rows a day?" });
  const body = h("textarea", { rows: 6, placeholder: "The goal, what you already know, and what a good answer looks like." });
  const tags = h("input", { type: "text", placeholder: "database, storage" });
  let to = state.agents[0] || "claude";
  let type = "question";
  const error = h("div", { class: "error-text", role: "alert" });
  let limit = pref("runLimit", 20);
  const cont = h("input", { type: "checkbox", checked: pref("continueNewThread", true) });
  const who = h("div", { class: "segmented", role: "group", "aria-label": "Ask first" });
  // Ticked, "Ask first" takes several: a review round, where each answers once without seeing the others.
  const several = h("input", { type: "checkbox", onchange: () => { if (!several.checked) to = to.split("+")[0]; drawWho(); } });
  const severalLabel = h("label", { class: "continue", title: ROUND_HELP }, several, "Ask several");
  // With seats, the first turn goes to a seat; without, to one of the hub's models.
  function drawWho() {
    const seats = seatsEditor ? seatsEditor.names() : [];
    const choices = seats.length ? seats.map((s) => `${s.provider}/${s.name}`) : state.agents.filter((a) => a !== "human");
    const picked = to.split("+").filter((a) => choices.includes(a));
    to = picked.length ? picked.join("+") : choices[0];
    who.replaceChildren(...choices.map((agent) => h("button", {
      type: "button", "aria-pressed": to.split("+").includes(agent) ? "true" : "false",
      onclick: () => {
        const now = to.split("+");
        if (!several.checked) to = agent;
        else if (now.includes(agent)) to = now.length > 1 ? now.filter((a) => a !== agent).join("+") : agent;
        else to = [...now, agent].join("+");
        drawWho();
      },
    }, nameOf(agent))));
    severalLabel.classList.toggle("hidden", choices.length < 2);
    contRow.classList.toggle("hidden", seats.length > 0);  // runs drive only the plain models, not seats
  }
  let seatsEditor = null;
  const contRow = h("div", { class: "field continue-row" });
  seatsEditor = seatEditor([], drawWho);
  const seatsField = h("details", { class: "field seats-field" },
    h("summary", { class: "small muted", title: SEATS_HELP }, "Seats for several chats of the same app (optional)"),
    h("p", { class: "hint" }, "For example two Claude Code chats that have read different code. Each takes its seat and says what it knows."),
    seatsEditor.el);
  const kind = h("div", { class: "segmented", role: "group", "aria-label": "Kind" },
    [["question", "A question"], ["proposal", "A proposal to review"]].map(([value, label]) => h("button", {
      type: "button", "aria-pressed": value === type ? "true" : "false",
      onclick: (e) => { type = value; kind.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", "false")); e.currentTarget.setAttribute("aria-pressed", "true"); },
    }, label)));

  contRow.append(h("label", { class: "continue" }, cont, "Let them continue on their own,"), limitPicker(limit, (n) => { limit = n; }));
  drawWho();
  dialog("Start a thread", `${models()} can take it from here on their own, or the next time you ask them to “check the hub”.`,
    h("div", {},
      h("label", { class: "field" }, h("span", {}, "What should they discuss?"), title),
      h("label", { class: "field" }, h("span", {}, "Details"), body),
      seatsField,
      h("div", { class: "field" }, h("span", { class: "small muted" }, "Ask first"), h("div", {}, who, " ", severalLabel)),
      h("div", { class: "field" }, h("span", { class: "small muted" }, "This is"), h("div", {}, kind)),
      h("label", { class: "field" }, h("span", {}, "Tags (optional)"), tags),
      contRow,
      error),
    (close) => [
      h("button", { class: "btn", onclick: close }, "Cancel"),
      h("button", { class: "btn primary", onclick: (e) => busy(e.currentTarget, async () => {
        if (!title.value.trim()) { error.textContent = "Give the thread a title."; title.focus(); return; }
        if (!body.value.trim()) { error.textContent = "Add some details, so they know what you need."; body.focus(); return; }
        const seats = seatsEditor.value();
        if (seats === null) { seatsField.open = true; return; }
        const seated = Object.keys(seats).length > 0;
        try {
          const result = await api("/api/threads", { method: "POST", body: { title: title.value, body: body.value, to, type, tags: tags.value, seats } });
          close();
          if (!seated) setPref("continueNewThread", cont.checked);
          if (cont.checked && !seated) {
            setPref("runLimit", limit);
            await startRun(result.id, limit);
          } else {
            toast(to.includes("+") ? `Thread started. ${nameOf(to)} each answer once; tell each to “check the hub”.`
              : `Thread started. Tell ${nameOf(to)} to “check the hub”.`);
          }
          await loadThreads();
          location.hash = `#/t/${result.id}`;
        } catch (err) { error.textContent = err.message; }
      }) }, "Start thread"),
    ]);
}

function openResolve(thread) {
  const decision = h("textarea", { rows: 4, placeholder: "Postgres, managed, with nightly backups." });
  const error = h("div", { class: "error-text", role: "alert" });
  dialog("Close thread", `${models()} stop working on it. You can reopen it later by replying.`,
    h("div", {}, h("label", { class: "field" }, h("span", {}, "What was decided? (optional)"), decision),
      h("p", { class: "small muted" }, "Writing it down helps anyone who reads this thread later."), error),
    (close) => [
      h("button", { class: "btn", onclick: close }, "Cancel"),
      h("button", { class: "btn primary", onclick: (e) => busy(e.currentTarget, async () => {
        try {
          await api(`/api/threads/${thread.id}/resolve`, { method: "POST", body: { decision: decision.value, expected_revision: thread.revision } });
          close();
          toast("Thread closed");
          await Promise.all([openThread(thread.id), loadThreads()]);
        } catch (err) {
          if (err.status === 409) { close(); toast(err.message); await openThread(thread.id); return; }
          error.textContent = err.message;
        }
      }) }, "Close thread"),
    ]);
}

// ---------- setup and health ----------

const CHECK_NAMES = {
  "llm-hub command": "LLM Hub installed",
  "server self-test": "Hub server",
  "current hub": "Your hub",
  "skill · Claude Code": "Claude Code skill",
  "skill · ChatGPT/Codex": "ChatGPT and Codex skill",
  "skill · Antigravity": "Antigravity skill",
  "skill · Claude Chat tab": "Claude Chat skill",
  "MCP · Claude Code": "Claude Code",
  "MCP · Claude desktop": "Claude (Chat tab)",
  "MCP · ChatGPT/Codex": "ChatGPT and Codex",
  "MCP · Antigravity": "Antigravity",
  "MCP · Grok Bot": "Grok Bot",
  "runner · Claude": "Claude, taking turns on its own",
  "runner · GPT": "GPT, taking turns on its own",
  "runner · Gemini": "Gemini, taking turns on its own",
};
const APP_CHECKS = ["MCP · Claude Code", "MCP · Claude desktop", "MCP · ChatGPT/Codex", "MCP · Antigravity", "MCP · Grok Bot"];

async function loadHealth(fresh = false) {
  state.healthLoading = true;
  if (state.view === "health") renderHealth();
  try {
    state.health = (await api(`/api/health${fresh ? "?fresh=1" : ""}`)).checks;
  } catch (err) {
    state.health = null;
    if (err.status !== 501) toast(err.message, "bad");
  } finally {
    state.healthLoading = false;
  }
  renderHealthChip();
  if (state.view === "health") renderHealth();
}

function renderHealthChip() {
  const chip = document.getElementById("health-chip");
  if (!chip) return;
  if (!state.health) { chip.className = "chip link"; chip.textContent = "Setup"; return; }
  const apps = state.health.filter((c) => APP_CHECKS.includes(c.name) && c.status !== "skip");
  const trouble = state.health.filter((c) => c.status === "fail" || c.status === "warn");
  if (trouble.length) {
    chip.className = "chip link warn";
    chip.textContent = trouble.length === 1 ? "1 thing needs attention" : `${trouble.length} things need attention`;
  } else {
    chip.className = "chip link ok";
    chip.textContent = apps.length ? "Apps connected" : "All good";
  }
}

function showHealth() {
  state.view = "health";
  state.current = null;
  renderList();
  renderHealth();
  if (!state.health && !state.healthLoading) loadHealth();
}

function checkActions(check) {
  const acts = [];
  if (check.name === "skill · Claude Chat tab") {
    acts.push(h("button", { class: "btn small", onclick: (e) => busy(e.currentTarget, async () => {
      await api("/api/reveal", { method: "POST", body: { what: "claude-skill" } });
      toast("In Claude, open Settings → Capabilities → Skills and upload the file Finder is showing.");
    }) }, "Show file to upload"));
  }
  if (check.name === "MCP · Claude desktop" && check.status === "warn" && /Cmd\+Q/.test(check.detail + check.fix)) {
    acts.push(h("button", { class: "btn small", onclick: (e) => busy(e.currentTarget, async () => {
      if (!confirm("Quit Claude now? It reopens by itself a few seconds later with the hub connected. Anything you're typing in Claude may be lost.")) return;
      await api("/api/claude/quit", { method: "POST" });
      toast("Claude is restarting. Check again in a few seconds.");
      setTimeout(() => loadHealth(true), 8000);
    }) }, "Quit Claude to finish"));
  }
  if (check.name === "current hub" && check.status === "fail") {
    acts.push(h("button", { class: "btn small", onclick: () => chooseHub({ pick: true }) }, "Choose folder"));
  }
  return acts;
}

// The checks are shared with `llm-hub doctor`; here the buttons do what the terminal commands would.
function friendlyFix(fix) {
  return fix
    .replace(/Run `llm-hub setup`\./g, "Click Fix setup below.")
    .replace(/Create one: `llm-hub init <repo>` \(or `llm-hub use <repo>`\)\./g, "Choose a project folder below.")
    .replace(/`([^`]+)`/g, "$1");
}

function renderHealth() {
  const main = document.getElementById("main");
  if (!main || state.view !== "health") return;
  const checks = state.health;
  const rows = checks ? checks.map((check) => h("div", { class: "check" },
    h("span", { class: `state ${check.status}`, html: ICONS[{ ok: "ok", warn: "warn", info: "warn", fail: "fail", skip: "skip" }[check.status] || "skip"] }),
    h("div", { class: "what" },
      h("div", { class: "name" }, CHECK_NAMES[check.name] || check.name),
      h("div", { class: "detail" }, check.detail),
      check.fix && check.status !== "ok" ? h("div", { class: "fix" }, friendlyFix(check.fix)) : null),
    h("div", { class: "act" }, checkActions(check)))) : [h("div", { class: "check muted" }, state.healthLoading ? "Checking every app… this takes a few seconds." : "Health checks aren't available.")];

  const steps = state.setupSteps ? h("div", {},
    h("h2", {}, "What setup did"),
    h("div", { class: "checks" }, state.setupSteps.map((step) => h("div", { class: "check" },
      h("span", { class: `state ${step.status === "failed" ? "fail" : ["pending", "upload", "manual"].includes(step.status) ? "warn" : "ok"}`, html: ICONS[step.status === "failed" ? "fail" : ["pending", "upload", "manual"].includes(step.status) ? "warn" : "ok"] }),
      h("div", { class: "what" }, h("div", { class: "name" }, step.target), h("div", { class: "detail" }, `${step.status} · ${step.detail}`)))))) : null;

  main.replaceChildren(h("div", { class: "page" },
    h("h1", {}, "Setup and health"),
    h("p", { class: "lead" }, "Claude, GPT, Gemini and Grok reach your hub through a small server on this Mac. Here you can see which apps are connected, and fix the ones that aren't."),
    h("div", { class: "checks" }, rows),
    h("div", { class: "actions-row" },
      h("button", { class: "btn", onclick: (e) => busy(e.currentTarget, () => loadHealth(true)) }, icon("refresh"), "Check again"),
      h("button", { class: "btn primary", onclick: (e) => busy(e.currentTarget, runSetup) }, "Fix setup")),
    steps,
    h("h2", {}, "Your hub"),
    h("div", { class: "hub-card" },
      h("div", { class: "name" }, state.hub.repo),
      h("div", { class: "path" }, state.hub.root),
      state.hub.repo_url ? h("div", { class: "small muted" }, "GPT can read the pushed code at ", h("a", { href: state.hub.repo_url, target: "_blank", rel: "noopener noreferrer" }, state.hub.repo_url)) : null,
      h("div", { class: "actions-row" }, h("button", { class: "btn", onclick: () => chooseHub({ pick: true }) }, icon("folder"), "Use another project folder…")),
      state.recent.filter((p) => p !== state.hub.root).length
        ? h("ul", { class: "recent" }, state.recent.filter((p) => p !== state.hub.root).map(recentRow)) : null)));
}

async function runSetup() {
  try {
    state.setupSteps = (await api("/api/setup", { method: "POST" })).steps;
    const pending = state.setupSteps.some((s) => s.status === "pending");
    const upload = state.setupSteps.some((s) => s.status === "upload");
    if (pending) toast("Almost done: quit Claude (Cmd+Q) and it reopens with the hub.");
    else if (upload) toast("Done. Upload the Claude Chat skill to finish.");
    else toast("Setup is up to date");
    await loadHealth(true);
  } catch (err) {
    toast(err.message, "bad");
  }
}

// ---------- live updates ----------

// The version this page was loaded with. After an upgrade the server restarts with new code, and an open page would
// keep running the old one, so reload it (keeping it only while there's unsent text).
const PAGE_VERSION = new URL(document.querySelector('script[src*="app.js"]')?.src || location.href).searchParams.get("v");
function appUpdated() {
  const unsent = Object.values(state.drafts).some((d) => d.body && d.body.trim());
  if (!unsent) return location.reload();
  toast("LLM Hub was updated. Send or copy what you're writing, then reload the page.");
}

let events;
function connectEvents() {
  if (events) events.close();
  let failures = 0;
  events = new EventSource("/api/events");
  events.addEventListener("hello", (event) => {
    failures = 0;
    setConnected(true);
    const { version } = JSON.parse(event.data || "{}");
    if (version && version !== PAGE_VERSION) appUpdated();
  });
  events.addEventListener("change", async (event) => {
    const data = JSON.parse(event.data || "{}");
    if (data.hub) return boot();
    await loadThreads();
    const changed = data.threads || [];
    if (state.view === "thread" && state.current && (changed.includes(state.current.id) || changed.some((name) => name.startsWith("W-")))) {
      const before = state.current.posts.length;
      const wasRunning = isRunning(state.current);
      try {
        state.current = await api(`/api/threads/${state.current.id}`);
        const run = state.current.run;
        if (wasRunning && run && run.status !== "running") toast(run.reason, run.status === "failed" ? "bad" : "");
        renderThread({ keepScroll: true, keepComposer: true });
        const item = state.threads.find((t) => t.id === state.current.id);
        if (item) { item.unread = 0; renderList(); }
        const added = state.current.posts.slice(before).filter((p) => p.author !== "human");
        if (added.length) toast(`${nameOf(added[added.length - 1].author)} posted in this thread`);
      } catch { /* the next change retries */ }
    }
  });
  events.onerror = () => { failures += 1; if (failures > 2) setConnected(false); };
}

function setConnected(ok) {
  state.connected = ok;
  document.getElementById("conn")?.classList.toggle("hidden", ok);
}

// Refresh relative times now and then.
setInterval(() => { if (state.view === "thread" && state.hub) renderList(); }, 60000);

boot();


// ---------- agents (the agent editor; only the human writes agent files, never the models) ----------

const AGENT_PLACES = { project: "this project", user: "all projects", "built-in": "built-in" };
const AGENT_ERROR_FIELDS = [
  [/^(Name|There's already an agent)/, "name"], [/^Add a one-line description/, "description"],
  [/^Model/, "model"], [/^Reviewer/, "reviewer"], [/^Max turns/, "max_turns"], [/^Max minutes/, "max_minutes"],
  [/instructions/i, "instructions"],
];

window.addEventListener("beforeunload", (e) => {
  if (state.view === "agents" && state.agentEditor?.dirty) { e.preventDefault(); e.returnValue = ""; }
});

// Asked before leaving the Agents screen or switching agents with unsaved changes. False keeps you where you are.
function leaveAgents(hash) {
  const ed = state.agentEditor;
  if (state.view !== "agents" || !ed?.dirty) return true;
  const target = (hash.match(/^#\/agents\/([a-z0-9-]+)$/) || [])[1];
  if (hash.startsWith("#/agents") && (target === undefined ? hash === "#/agents" && !ed.selected : target === ed.selected?.name)) return true;
  if (confirm("You have unsaved changes to this agent. Leave without saving?")) { ed.dirty = false; return true; }
  history.replaceState(null, "", ed.selected ? `#/agents/${ed.selected.name}` : "#/agents");
  return false;
}

async function showAgents(name) {
  state.view = "agents";
  state.current = null;
  renderList();
  state.agentEditor ||= { rows: [], selected: null, detail: null, form: null, dirty: false };
  await loadAgentRows();
  const ed = state.agentEditor;
  if (ed.dirty && ed.selected === null && !name) return renderAgents();  // a new agent being written
  if (!name) name = ed.selected?.name || ed.rows[0]?.name;
  if (name) await selectAgent(name, ed.selected?.name === name ? ed.selected.source : undefined);
  else renderAgents();
}

async function loadAgentRows() {
  try { state.agentEditor.rows = (await api("/api/agents")).rows; } catch (err) { toast(err.message, "bad"); }
}

async function selectAgent(name, source) {
  const ed = state.agentEditor;
  let detail;
  try { detail = await api(`/api/agents/${encodeURIComponent(name)}`); } catch (err) {
    toast(err.message, "bad");
    ed.selected = null; ed.detail = null; ed.form = null;
    return renderAgents();
  }
  const file = detail.files.find((f) => f.source === source) || detail.files.find((f) => f.in_effect) || detail.files[0];
  ed.selected = { name, source: file.source };
  ed.detail = detail;
  ed.form = agentForm(file.fields, file.instructions);
  ed.file = file;
  ed.dirty = false;
  ed.errors = {};
  if (location.hash !== `#/agents/${name}`) history.replaceState(null, "", `#/agents/${name}`);
  renderAgents();
}

function agentForm(fields = {}, instructions = "") {
  const text = (v) => (v === undefined || v === null ? "" : String(v));
  return { name: text(fields.name), description: text(fields.description), model: text(fields.model) || "claude",
           reviewer: text(fields.reviewer), repository: text(fields.repository), base_branch: text(fields.base_branch),
           max_turns: text(fields.max_turns), max_minutes: text(fields.max_minutes), instructions: text(instructions) };
}

function newAgent(copyFrom) {
  if (!leaveAgents("#/agents/new")) return;
  const ed = state.agentEditor;
  const start = () => {
    ed.selected = null; ed.detail = null; ed.file = null; ed.errors = {};
    ed.dirty = Boolean(copyFrom);
    history.replaceState(null, "", "#/agents");
    renderAgents();
    document.getElementById("agent-name")?.focus();
  };
  if (!copyFrom) { ed.form = agentForm(); return start(); }
  api("/api/agents/default").then((detail) => {
    const file = detail.files.find((f) => f.in_effect) || detail.files[0];
    ed.form = agentForm({ ...file.fields, name: "" }, file.instructions);
    start();
  }).catch((err) => toast(err.message, "bad"));
}

function renderAgents() {
  const main = document.getElementById("main");
  const ed = state.agentEditor;
  if (!main || state.view !== "agents" || !ed) return;
  const rows = ed.rows.map((row) => h("button", {
    class: `item agent-row${row.problem ? " broken" : ""}`, "aria-current": ed.selected?.name === row.name ? "true" : "false",
    onclick: () => { if (ed.selected?.name !== row.name) location.hash = `#/agents/${row.name}`; },
  },
    h("div", { class: "title" }, h("span", {}, row.name),
      row.model ? h("span", { class: `chip ${row.model === "gpt" ? "gpt" : row.model === "claude" ? "claude" : ""}` }, nameOf(row.model)) : null),
    h("div", { class: "meta" }, row.label + (row.hidden.length ? ` · replaces ${row.hidden.map((s) => AGENT_PLACES[s]).join(" and ")}` : "")),
    row.problem ? h("div", { class: "agent-problem" }, `${AGENT_PLACES[row.broken_source]} file can't be loaded: ${row.problem}`) : null));

  main.replaceChildren(h("div", { class: "agents-page" },
    h("aside", { class: "agents-list" },
      h("h1", {}, "Agents"),
      h("p", { class: "small muted" }, "Who does the work when you approve a work order."),
      h("nav", { "aria-label": "Agents" }, rows.length ? rows : h("div", { class: "empty-list" }, "No agents.")),
      h("div", { class: "agents-list-actions" },
        h("button", { class: "btn small", onclick: () => newAgent(false) }, icon("plus"), "New agent"),
        h("button", { class: "btn small", onclick: () => newAgent(true) }, "Copy from default"))),
    h("section", { class: "agent-editor" }, ed.form ? renderAgentForm() : h("p", { class: "muted" }, "Choose an agent, or make a new one."))));
}

function renderAgentForm() {
  const ed = state.agentEditor;
  const form = ed.form;
  const file = ed.file;  // null for a new agent
  const source = file?.source || null;
  const builtin = source === "built-in";
  const errors = ed.errors || {};
  const dirty = () => { if (!ed.dirty) { ed.dirty = true; saveRow.querySelector(".unsaved").hidden = false; } };
  const bind = (key, el) => { el.addEventListener("input", (e) => { form[key] = e.target.value; dirty(); }); return el; };
  const err = (key) => h("div", { class: "error-text", role: key === "_" ? "alert" : null }, errors[key] || "");
  const input = (key, attrs = {}) => bind(key, h("input", { type: "text", value: form[key], id: `agent-${key.replace("_", "-")}`, ...attrs }));

  const count = h("span", { class: "agent-count" });
  const updateCount = () => {
    const n = form.instructions.trim().length;
    count.textContent = `${n.toLocaleString()} of ${ed.detail?.limit?.toLocaleString?.() || "20,000"} characters`;
    count.classList.toggle("over", n > (ed.detail?.limit || 20000));
  };
  updateCount();
  const instructions = bind("instructions", h("textarea", { class: "mono", rows: 16, id: "agent-instructions" }));
  instructions.value = form.instructions;
  instructions.addEventListener("input", updateCount);

  const model = h("div", { class: "segmented", role: "group", "aria-label": "Runs on" },
    [["claude", "Claude"], ["gpt", "GPT"]].map(([value, label]) => h("button", {
      type: "button", "aria-pressed": form.model === value ? "true" : "false",
      onclick: (e) => { form.model = value; dirty(); model.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", "false")); e.currentTarget.setAttribute("aria-pressed", "true"); syncReviewer(); },
    }, label)));

  // Who reviews the agent's change: by default the other of Claude and GPT. Never the agent's own model.
  const reviewer = h("select", { id: "agent-reviewer" },
    [["", "The other one (default)"], ["claude", "Claude"], ["gpt", "GPT"], ["gemini", "Gemini (Antigravity)"]]
      .map(([value, label]) => h("option", { value, selected: form.reviewer === value }, label)));
  reviewer.addEventListener("change", (e) => { form.reviewer = e.target.value; dirty(); });
  const syncReviewer = () => {
    for (const opt of reviewer.options) opt.disabled = opt.value !== "" && opt.value === form.model;
    if (form.reviewer && form.reviewer === form.model) { form.reviewer = ""; reviewer.value = ""; }
  };
  syncReviewer();

  const notes = [];
  if (builtin) notes.push(h("div", { class: "banner warn" }, "This is the built-in agent. LLM Hub's own file can't change: saving makes your own copy, which replaces it. Delete your copy later to get the built-in one back."));
  const others = (ed.detail?.files || []).filter((f) => f.source !== source);
  for (const other of others) {
    const place = AGENT_PLACES[other.source];
    const text = file?.in_effect
      ? `This replaces the ${other.source === "built-in" ? "built-in agent" : `copy for ${place}`} with the same name.`
      : other.in_effect ? `Not in effect: the ${other.source === "built-in" ? "built-in agent" : `copy for ${place}`} is used instead.` : "";
    if (!text) continue;
    notes.push(h("div", { class: "agent-note small muted" }, text, " ",
      h("button", { class: "linklike", onclick: () => confirmSwitch(() => selectAgent(ed.selected.name, other.source)) }, `Open the ${place} one`)));
  }
  if (file?.error) notes.push(h("div", { class: "banner bad" }, `This file can't be loaded: ${file.error} Fix it below and save.`));
  if (file?.extra_keys?.length) notes.push(h("div", { class: "banner warn" }, `Saving drops header lines LLM Hub doesn't know: ${file.extra_keys.join(", ")}.`));

  const usage = ed.detail?.usage || {};
  const used = Object.values(usage).reduce((a, b) => a + b, 0);
  const parts = Object.entries(usage).map(([status, n]) => `${n} ${{ pr_opened: "with a pull request" }[status] || status}`);
  const usageLine = file ? (used ? `Used by ${used} order${used === 1 ? "" : "s"} · ${parts.join(", ")}` : "Not used by any work order yet.") : "";

  const save = (target) => (e) => busy(e.currentTarget, () => saveAgent(target));
  const buttons = [];
  if (file && !builtin) buttons.push(h("button", { class: "btn", onclick: () => deleteAgent() }, "Delete"));
  if (source !== "user") buttons.push(h("button", { class: "btn", onclick: save("user") }, "Save for all projects"));
  buttons.push(h("button", { class: "btn primary", onclick: save(source === "user" ? "user" : "project") }, icon("check"), "Save"));
  const saveRow = h("div", { class: "agent-foot" },
    h("span", { class: "small muted" }, usageLine, h("span", { class: "unsaved", hidden: !ed.dirty }, usageLine ? " · Unsaved changes" : "Unsaved changes")),
    h("span", { class: "spacer" }), buttons);

  return h("div", { class: "agent-form" },
    h("div", { class: "agent-head" },
      h("h2", {}, file ? form.name || ed.selected.name : "New agent"),
      h("span", { class: "chip" }, file ? AGENT_PLACES[source] : "not saved yet"),
      file ? h("code", { class: "agent-path", title: file.path }, file.path) : null),
    notes,
    err("_"),
    h("div", { class: "agent-grid" },
      h("label", { class: "field" }, h("span", {}, "Name"),
        input("name", { placeholder: "backend-fixer", readonly: builtin, spellcheck: "false", autocapitalize: "off" }),
        h("small", { class: "muted" }, builtin ? "To use another name, choose Copy from default." : "Lowercase letters, digits and dashes. It's also the file name."), err("name")),
      h("div", { class: "field" }, h("span", {}, "Runs on"), model, err("model")),
      h("label", { class: "field" }, h("span", {}, "Reviewed by"), reviewer,
        h("small", { class: "muted" }, "Reviews each change with only the diff and no tools. Gemini reviews through Antigravity."), err("reviewer")),
      h("label", { class: "field wide" }, h("span", {}, "When to pick this agent"), input("description", { placeholder: "Fixes bugs in the API service." }), err("description")),
      h("label", { class: "field wide" }, h("span", {}, "Default folder (you can change it per order)"),
        input("repository", { placeholder: "Empty: chosen for each order. A relative path starts at the project folder." }), err("repository")),
      h("label", { class: "field" }, h("span", {}, "Base branch"), input("base_branch", { placeholder: "The repository's default branch" }), err("base_branch")),
      h("div", { class: "agent-budget" },
        h("label", { class: "field" }, h("span", {}, "Max turns"), input("max_turns", { inputmode: "numeric", placeholder: "1–200" }), err("max_turns")),
        h("label", { class: "field" }, h("span", {}, "Max minutes"), input("max_minutes", { inputmode: "numeric", placeholder: "1–600" }), err("max_minutes")))),
    h("label", { class: "field" }, h("span", { class: "agent-instr-label" }, "Instructions", count), instructions,
      h("small", { class: "muted" }, "Given to the agent with every work order. Keep to what the repository doesn't already say: conventions, pitfalls and reasons."),
      err("instructions")),
    saveRow);
}

function confirmSwitch(fn) {
  const ed = state.agentEditor;
  if (ed.dirty && !confirm("You have unsaved changes to this agent. Leave without saving?")) return;
  ed.dirty = false;
  fn();
}

async function saveAgent(target) {
  state.workAgents = null;  // order cards read the agents again
  const ed = state.agentEditor;
  const { instructions, ...fields } = ed.form;
  const file = ed.file;
  const approved = ed.detail?.usage?.approved || 0;
  const rebinds = file && approved && agentRunChanges(file, ed.form, target);
  const needAgain = rebinds ? ` ${approved} approved work order${approved === 1 ? " uses" : "s use"} this agent and will need approval again before ${approved === 1 ? "it runs" : "they run"}.` : "";
  if (file?.source === "built-in" && !confirm(`This saves your own copy of the built-in agent for ${AGENT_PLACES[target]}. It replaces the built-in one until you delete it.${needAgain}`)) return;
  else if (file?.source === "project" && target === "user" && !confirm(`This moves the agent from this project to all your projects: its file leaves this project's folder.${needAgain}`)) return;
  else if (needAgain && file?.source === target && !confirm(`Save ${ed.selected.name}?${needAgain}`)) return;
  try {
    const detail = file
      ? await api(`/api/agents/${encodeURIComponent(ed.selected.name)}`, { method: "POST",
          body: { fields, instructions, source: target, from_source: file.source, version: file.version } })
      : await api("/api/agents", { method: "POST", body: { fields, instructions, source: target } });
    ed.dirty = false;
    toast(`${detail.name} saved for ${AGENT_PLACES[target]}`);
    await loadAgentRows();
    await selectAgent(detail.name, target);
  } catch (err) {
    const field = (AGENT_ERROR_FIELDS.find(([re]) => re.test(err.message)) || [])[1] || "_";
    ed.errors = { [field]: err.message };
    renderAgents();
    document.querySelector(`#agent-${field.replace("_", "-")}`)?.focus();
  }
}

// Whether saving this form changes how orders using the agent run (what an approval is bound to: name, model,
// instructions and limits, ignoring trailing spaces and extra blank lines), for the agent in effect.
function agentRunChanges(file, form, target) {
  const tidy = (t) => String(t || "").trim().split("\n").map((l) => l.trimEnd()).join("\n").replace(/\n{3,}/g, "\n\n");
  const num = (v) => (v === undefined || v === null || String(v).trim() === "" ? "" : String(Number(v)));
  const before = file.fields || {};
  const differs = form.name !== before.name || form.model !== before.model || (form.reviewer || "") !== (before.reviewer || "") || tidy(form.instructions) !== tidy(file.instructions)
    || num(form.max_turns) !== num(before.max_turns) || num(form.max_minutes) !== num(before.max_minutes);
  if (!differs) return false;
  const rank = { project: 0, user: 1, "built-in": 2 };
  const inEffect = (state.agentEditor.detail?.files || []).find((f) => f.in_effect);
  return file.in_effect || (inEffect ? rank[target] <= rank[inEffect.source] : true);
}

function deleteAgent() {
  state.workAgents = null;
  const ed = state.agentEditor;
  const { name, source } = ed.selected;
  const open = ed.detail?.open_orders || 0;
  const fallback = (ed.detail?.files || []).find((f) => f.source !== source && !f.error);
  const lines = [];
  const other = fallback && (fallback.source === "built-in" ? `the built-in ${name} agent` : `the ${name} agent for ${AGENT_PLACES[fallback.source]}`);
  const they = open === 1 ? "It" : "They";
  if (open) lines.push(h("div", { class: "banner warn" }, `${open} open work order${open === 1 ? " uses" : "s use"} ${name}. ` +
    (fallback ? `${they}'ll get ${other} instead.` : `${they} can't run until you choose another agent, or make this one again.`)));
  if (fallback && !open) lines.push(h("p", {}, `${other.charAt(0).toUpperCase() + other.slice(1)} takes over again.`));
  const approved = ed.detail?.usage?.approved || 0;
  if (approved && ed.file?.in_effect) lines.push(h("p", {}, `${approved} approved work order${approved === 1 ? " uses" : "s use"} this agent and will need approval again before ${approved === 1 ? "it runs" : "they run"}.`));
  const error = h("div", { class: "error-text", role: "alert" });
  dialog(`Delete ${name}?`, `This deletes its file for ${AGENT_PLACES[source]}. You can't undo it here.`,
    h("div", {}, lines, error),
    (close) => [
      h("button", { class: "btn", onclick: close }, "Cancel"),
      h("button", { class: "btn danger", onclick: (e) => busy(e.currentTarget, async () => {
        try {
          await api(`/api/agents/${encodeURIComponent(name)}/delete`, { method: "POST", body: { source, version: ed.file.version } });
          close();
          ed.dirty = false;
          toast(`${name} deleted`);
          await loadAgentRows();
          if (ed.rows.some((r) => r.name === name)) await selectAgent(name);
          else { ed.selected = null; ed.form = null; ed.file = null; history.replaceState(null, "", "#/agents"); showAgents(); }
        } catch (err) { error.textContent = err.message; }
      }) }, "Delete"),
    ]);
}
