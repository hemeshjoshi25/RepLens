# RepoLens Guide

**RepoLens** connects to any **GitHub**, **Azure DevOps**, or **local folder** repository (any language, code repo, or agent/skill repo) and produces a **4-tab progressive Knowledge Graph**:

1. **Overview & Layers** — 30-second summary and clickable architecture layers.
2. **Workflows** — Step-by-step execution flows from entry points.
3. **Files & Design** — Searchable file cards with a detail drawer (role, methods, dependencies).
4. **Method Graph** — Interactive visual graph of method/component relationships.

---

## Project Structure

- `AGENTS.md` — Root orchestrator instructions for Antigravity (4-phase pipeline + 1-call fast path).
- `cli.py` — Standalone 1-call CLI integration (`gemini`, `agy`, or `REPOLENS_CLI`).
- `app.py` — FastAPI Web UI (`http://127.0.0.1:8000`) with an **In-Memory Repos** history selector (`/api/history`).
- `.agents/plugins/repolens/` — Antigravity plugin bundle:
  - `mcp/repolens_mcp.py` — MCP server exposing `fetch_repo_tree`, `read_repo_file`, `extract_repo_signals`, and `render_knowledge_graph`.
  - `skills/` — `repo-connector`, `code-architecture-mapper`, `workflow-tracer`, `knowledge-graph-builder`.
- `artifacts/<repo_id>/` — Persisted `graph.html` and `graph.json` per repository (updated in place on re-runs).
- `logs/<repo_id>.log` — Per-repository run log (appended/updated on re-runs).

---

## How to Run

### 1. Inside Antigravity (Recommended — Zero Extra Setup)
Ask in chat:
> *"Analyze `https://github.com/pallets/flask` with RepoLens"*

### 2. Standalone CLI (`cli.py`)
Requires `gemini` or `agy` on `PATH` (or `REPOLENS_CLI` env var):
```powershell
python cli.py https://github.com/pallets/flask
```
Outputs `artifacts/pallets_flask/graph.html`, `artifacts/pallets_flask/graph.json`, and `logs/pallets_flask.log`.

### 3. Web UI (`app.py`)
```powershell
python app.py
```
Open `http://127.0.0.1:8000`, paste any GitHub/Azure/local repo (or click **Example: pallets/flask**), and switch between previously analyzed repos via **In-Memory Repos**.

---

## Private Repositories

Set environment variables or pass `--token`:
- **GitHub**: `GITHUB_TOKEN`
- **Azure DevOps**: `AZURE_DEVOPS_PAT`
