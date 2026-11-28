"""RepoLens Web UI: Serves the Knowledge Graph UI and keeps analyzed repos (HTML + details) in memory."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import uvicorn

import cli as repolens_cli

app = FastAPI(title="RepoLens UI")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory store of analyzed repositories: {repo_id: {repo_name, source, stats, graph, html, analyzed_at}}
REPO_MEMORY: dict[str, dict] = {}

UI_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>RepoLens — CLI Repo Knowledge Graph</title>
<style>
  :root { --bg:#0b1020; --surface:#131a2e; --border:#2a365c; --text:#e6ecff; --muted:#9aa7cc; --accent:#6366f1; }
  @media (prefers-color-scheme: light) {
    :root { --bg:#f8fafc; --surface:#ffffff; --border:#cbd5e1; --text:#0f172a; --muted:#475569; --accent:#4f46e5; }
  }
  * { box-sizing: border-box; }
  body { margin:0; font-family: system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--text); display:flex; flex-direction:column; height:100vh; }
  .bar { padding:12px 20px; background:var(--surface); border-bottom:1px solid var(--border); display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
  input, select { padding:8px 12px; border-radius:8px; border:1px solid var(--border); background:var(--bg); color:var(--text); font-size:13px; }
  button { padding:8px 14px; border-radius:8px; border:none; background:var(--accent); color:#fff; font-weight:600; font-size:13px; cursor:pointer; }
  button.sec { background:transparent; border:1px solid var(--border); color:var(--text); }
  button:disabled { opacity:.6; cursor:wait; }
  .status { font-size:13px; color:var(--muted); margin-left:auto; }
  iframe { flex:1; width:100%; border:none; }
</style>
</head>
<body>
  <form class="bar" id="f">
    <strong style="font-size:16px;">RepoLens</strong>
    <input id="src" placeholder="GitHub URL (e.g. https://github.com/pallets/flask), Azure DevOps URL, or local path" style="flex:2;min-width:250px;" required />
    <input id="ref" placeholder="Branch (opt)" style="width:105px;" />
    <input id="tok" type="password" placeholder="Repo Token (opt)" style="width:125px;" />
    <button type="submit" id="btn">Build Graph (CLI)</button>
    <button type="button" class="sec" onclick="useExample()">Example: pallets/flask</button>
    <select id="hist" onchange="loadFromMemory(this.value)"><option value="">In-Memory Repos (0)</option></select>
    <span class="status" id="st">Ready</span>
  </form>
  <iframe id="frame" title="RepoLens Knowledge Graph"></iframe>
<script>
async function refreshHistory(selectId = '') {
  const res = await fetch('/api/history');
  const items = await res.json();
  const sel = document.getElementById('hist');
  sel.innerHTML = `<option value="">In-Memory Repos (${items.length})</option>` +
    items.map(i => `<option value="${i.repo_id}">${i.repo_name} (${i.stats.files} files)</option>`).join('');
  if (selectId) sel.value = selectId;
}
async function loadFromMemory(repoId) {
  if (!repoId) return;
  const res = await fetch('/api/history/' + encodeURIComponent(repoId));
  const data = await res.json();
  document.getElementById('frame').srcdoc = data.html;
  document.getElementById('st').textContent = `Loaded from memory: ${data.repo_name}`;
}
function useExample() {
  document.getElementById('src').value = 'https://github.com/pallets/flask';
  document.getElementById('f').requestSubmit();
}
document.getElementById('f').onsubmit = async (e) => {
  e.preventDefault();
  const btn = document.getElementById('btn'), st = document.getElementById('st');
  btn.disabled = true; st.textContent = 'Running 1-call CLI analysis...';
  try {
    const res = await fetch('/api/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source: document.getElementById('src').value.trim(),
        ref: document.getElementById('ref').value.trim(),
        token: document.getElementById('tok').value.trim()
      })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Analysis failed');
    document.getElementById('frame').srcdoc = data.html;
    st.textContent = `Done: ${data.stats.layers} layers, ${data.stats.workflows} workflows, ${data.stats.method_edges} method links`;
    await refreshHistory(data.repo_id);
  } catch (err) {
    st.textContent = 'Error: ' + err.message;
  } finally {
    btn.disabled = false;
  }
};
refreshHistory();
</script>
</body>
</html>"""


class AnalyzeReq(BaseModel):
    source: str
    ref: str = ""
    token: str = ""
    cli: str = ""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return UI_HTML


@app.post("/api/analyze")
def analyze(req: AnalyzeReq) -> dict:
    try:
        record = repolens_cli.analyze_via_cli(req.source, ref=req.ref, token=req.token, cli=req.cli)
        REPO_MEMORY[record["repo_id"]] = record
        return {
            "repo_id": record["repo_id"],
            "repo_name": record["repo_name"],
            "stats": record["stats"],
            "artifact_dir": record["artifact_dir"],
            "html": record["html"],
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/history")
def list_history() -> list[dict]:
    return [
        {
            "repo_id": r["repo_id"],
            "repo_name": r["repo_name"],
            "source": r["source"],
            "analyzed_at": r["analyzed_at"],
            "stats": r["stats"],
            "artifact_dir": r["artifact_dir"],
        }
        for r in REPO_MEMORY.values()
    ]


@app.get("/api/history/{repo_id}")
def get_history(repo_id: str) -> dict:
    if repo_id not in REPO_MEMORY:
        raise HTTPException(status_code=404, detail=f"Repo '{repo_id}' not found in memory")
    return REPO_MEMORY[repo_id]


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
