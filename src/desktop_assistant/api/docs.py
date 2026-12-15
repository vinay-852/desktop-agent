# ruff: noqa: E501 - the explorer is embedded HTML and CSS, where long lines are normal.
"""A self-contained API explorer, served at / with no external assets.

It works offline and on a machine with no internet access, which is the point of the
whole project. The token lives in session storage only, so closing the tab forgets it.
"""

from __future__ import annotations

EXPLORER_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Local Desktop Assistant API</title>
<style>
  :root { color-scheme: light dark; }
  body { font: 14px/1.5 ui-monospace, SFMono-Regular, Menlo, monospace; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; }
  h1 { font-size: 1.4rem; }
  h2 { font-size: 1.1rem; margin-top: 2rem; }
  .row { display: flex; gap: .5rem; margin: .75rem 0; flex-wrap: wrap; }
  input, select, textarea, button { font: inherit; padding: .4rem .5rem; border: 1px solid #8884; border-radius: 4px; background: transparent; color: inherit; }
  input[type=password] { width: 22rem; }
  #path { flex: 1 1 24rem; }
  textarea { width: 100%; min-height: 7rem; }
  pre { background: #8881; padding: .75rem; border-radius: 4px; overflow: auto; min-height: 3rem; }
  ul { list-style: none; padding: 0; }
  li { margin: .15rem 0; }
  li button { border: 0; background: none; cursor: pointer; padding: .1rem .2rem; text-align: left; }
  li button:hover { text-decoration: underline; }
  code { color: #0a7; }
  .muted { opacity: .7; }
</style>
</head>
<body>
<h1>Local Desktop Assistant API</h1>
<p class="muted">Served from this machine only. Send your local token as a bearer token; it is
kept in this tab's session storage and never written to disk.</p>

<div class="row">
  <input id="token" type="password" placeholder="DA_API_TOKEN" autocomplete="off">
  <button id="save">Use token</button>
  <a href="/api/openapi.json">OpenAPI document</a>
</div>

<div class="row">
  <select id="method">
    <option>GET</option><option>POST</option><option>PATCH</option><option>PUT</option><option>DELETE</option>
  </select>
  <input id="path" value="/api/v1/health">
  <button id="send">Send</button>
</div>

<textarea id="body" placeholder='Request body (JSON), for example {"title": "Book a van"}'></textarea>
<pre id="out">Ready.</pre>

<h2>Endpoints</h2>
<ul id="endpoints"></ul>

<script>
const ENDPOINTS = [
  ["GET", "/api/v1/health", "versions and schema version"],
  ["GET", "/api/v1/tasks", "list tasks"],
  ["POST", "/api/v1/tasks", "create a task"],
  ["GET", "/api/v1/tasks/{task_id}", "read a task"],
  ["PATCH", "/api/v1/tasks/{task_id}", "change a task (If-Match)"],
  ["POST", "/api/v1/tasks/{task_id}/complete", "mark done"],
  ["POST", "/api/v1/tasks/{task_id}/reopen", "reopen"],
  ["DELETE", "/api/v1/tasks/{task_id}", "soft-delete"],
  ["GET", "/api/v1/tasks/{task_id}/history", "history"],
  ["GET", "/api/v1/notes", "list notes"],
  ["POST", "/api/v1/notes", "create a note"],
  ["PATCH", "/api/v1/notes/{note_id}", "change or merge a note"],
  ["GET", "/api/v1/calendar?start=2026-12-15T00:00:00Z&end=2026-12-22T00:00:00Z&tz=Europe/London", "expand a week"],
  ["POST", "/api/v1/calendar", "create an event or series"],
  ["POST", "/api/v1/calendar/{event_id}/exceptions", "cancel or move one occurrence"],
  ["GET", "/api/v1/search?q=van", "search notes, tasks, messages"],
  ["GET", "/api/v1/workspaces", "allowed folders"],
  ["GET", "/api/v1/files?workspace=workspace&path=", "list a folder"],
  ["GET", "/api/v1/files/content?workspace=workspace&path=notes.txt", "read a file"],
  ["PUT", "/api/v1/files/content?workspace=workspace&path=notes.txt", "write a file"],
  ["GET", "/api/v1/hooks", "hook endpoints and deliveries"],
  ["POST", "/api/v1/streams", "start a streamed answer"],
  ["GET", "/api/v1/jobs", "background jobs"],
  ["GET", "/api/v1/jobs/{job_id}/events", "live progress for one job (SSE)"],
  ["GET", "/api/v1/queue", "queue counts and pause state"],
  ["GET", "/api/v1/events", "one live feed for all background work (SSE)"],
  ["POST", "/api/v1/uploads", "open a resumable upload"],
  ["PUT", "/api/v1/uploads/{upload_id}?offset=0", "append a chunk"],
  ["POST", "/api/v1/uploads/{upload_id}/complete", "finish and import"],
  ["GET", "/api/v1/schedules", "scheduled reminders and briefings"],
  ["GET", "/api/v1/briefing?tz=Europe/London", "today's briefing"],
  ["GET", "/api/v1/models", "models, prices and the default"],
  ["GET", "/api/v1/providers", "providers and key status"],
  ["GET", "/api/v1/costs", "spend so far"],
  ["GET", "/api/v1/assistants", "the built-in assistants"],
  ["POST", "/api/v1/assistants/chat/messages", "talk to an assistant"],
  ["POST", "/api/v1/index/scan", "index a workspace"],
  ["GET", "/api/v1/index", "index status"],
  ["GET", "/api/v1/documents", "indexed documents"],
  ["POST", "/api/v1/knowledge/search", "ranked passages with reasons"],
  ["POST", "/api/v1/knowledge/ask", "answer from documents, with sources"],
  ["GET", "/api/v1/contradictions", "where documents disagree"],
  ["GET", "/api/v1/eval/runs", "retrieval score trend"],
];

const tokenInput = document.getElementById("token");
const methodInput = document.getElementById("method");
const pathInput = document.getElementById("path");
const bodyInput = document.getElementById("body");
const out = document.getElementById("out");
const list = document.getElementById("endpoints");

tokenInput.value = sessionStorage.getItem("assistant-token") || "";
document.getElementById("save").onclick = () => {
  sessionStorage.setItem("assistant-token", tokenInput.value);
  out.textContent = tokenInput.value ? "Token saved for this tab." : "Token cleared.";
};

for (const [method, path, note] of ENDPOINTS) {
  const item = document.createElement("li");
  const button = document.createElement("button");
  button.textContent = method.padEnd(6) + " " + path;
  button.onclick = () => { methodInput.value = method; pathInput.value = path; };
  const caption = document.createElement("span");
  caption.className = "muted";
  caption.textContent = "  " + note;
  item.append(button, caption);
  list.append(item);
}

document.getElementById("send").onclick = async () => {
  const method = methodInput.value;
  const headers = { "Authorization": "Bearer " + tokenInput.value };
  const options = { method, headers };
  if (["POST", "PUT", "PATCH"].includes(method) && bodyInput.value.trim()) {
    headers["Content-Type"] = "application/json";
    options.body = bodyInput.value;
  }
  out.textContent = "Sending...";
  try {
    const response = await fetch(pathInput.value, options);
    const text = await response.text();
    let pretty = text;
    try { pretty = JSON.stringify(JSON.parse(text), null, 2); } catch (ignored) {}
    const requestId = response.headers.get("X-Request-Id") || "";
    const etag = response.headers.get("ETag") || "";
    out.textContent = response.status + " " + response.statusText +
      (requestId ? "  request " + requestId : "") + (etag ? "  ETag " + etag : "") +
      "\\n\\n" + pretty;
  } catch (error) {
    out.textContent = "Request failed: " + error;
  }
};
</script>
</body>
</html>
"""
