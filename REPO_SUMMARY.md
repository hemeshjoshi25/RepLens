# RepoLens — Project Blueprint & Summary

**RepoLens** is a lightweight, language-agnostic and repo-type-agnostic (`code`, `agent`, or `hybrid`) repository analyzer. It connects to **GitHub**, **Azure DevOps**, or **local folders** and generates a **4-tab progressive Knowledge Graph** so anyone can understand a repository in seconds without information overload.

---

## Core Design Principles

1. **Minimal Code**: Only 3 Python files (`repolens_mcp.py`, `cli.py`, `app.py`) + 1 static GitHub Pages UI (`docs/index.html`) + Markdown skills/orchestrator.
2. **No LLM SDK Lock-in**: Uses Antigravity's native orchestrator/subagents or a **1-call CLI integration** (`gemini`, `agy`, or `REPOLENS_CLI`).
3. **Progressive Disclosure**: Never dumps raw file trees or giant graphs. Splits understanding into 4 tabs:
   - **1. Overview & Layers** (30-second summary + clickable architecture layers)
   - **2. Workflows** (step-by-step cards side-by-side with a sequential tabular flow chart)
   - **3. Files & Design** (searchable, layer-filtered file cards + detail drawer)
   - **4. Method Graph** (directed solid arrows clipped to node borders vs. dashed undirected links)

---

## Directory Structure

```text
.
├── AGENTS.md                  # Root orchestrator rules (4-phase pipeline + 1-call fast path)
├── README.md                  # User & developer quick-start guide
├── cli.py                     # 1-call CLI runner, per-repo logs/ & artifacts/ persistence
├── app.py                     # FastAPI Web UI + CORS + in-memory REPO_MEMORY (/api/history)
├── repolens_graph.html        # Root Knowledge Graph of RepoLens itself
├── docs/
│   └── index.html             # Static GitHub Pages UI (connects to local app.py or loads HTML)
├── logs/
│   └── <repo_id>.log          # Per-repo run log (appended on re-runs)
├── artifacts/
│   └── <repo_id>/
│       ├── graph.html         # 4-tab interactive Knowledge Graph (updated on re-runs)
│       └── graph.json         # Structured RepoLens JSON (updated on re-runs)
└── .agents/plugins/repolens/
    ├── plugin.json            # Antigravity plugin manifest
    ├── mcp_config.json        # Registers repolens_mcp.py via stdio
    ├── mcp/
    │   └── repolens_mcp.py    # FastMCP server (4 tools)
    └── skills/
        ├── repo-connector/SKILL.md
        ├── code-architecture-mapper/SKILL.md
        ├── workflow-tracer/SKILL.md
        └── knowledge-graph-builder/SKILL.md
```

---

## Components to Recreate

### 1. MCP Server (`repolens_mcp.py`)
Expose 4 `FastMCP` tools:
- `fetch_repo_tree(source, ref, subpath, token, max_files)` — Supports local directories, GitHub REST API, and Azure DevOps Git Items API; detects `repo_kind` (`code`, `agent`, `hybrid`) and language counts.
- `read_repo_file(source, path, ref, token, max_lines)` — Reads a file with line numbers from any of the 3 sources.
- `extract_repo_signals(source, paths, ref, token)` — Extracts imports, definitions (Python `ast` + regex/Markdown headings), and call references in batches of up to 25 files.
- `render_knowledge_graph(graph_json, output_path)` — Renders the self-contained 4-tab HTML Knowledge Graph.

### 2. Knowledge Graph JSON Schema
```json
{
  "repo_name": "string",
  "repo_kind": "code | agent | hybrid",
  "summary": "1-2 sentences",
  "tech_stack": ["..."],
  "layers": [{"id": "...", "name": "...", "purpose": "...", "files": ["..."]}],
  "workflows": [{"id": "...", "name": "...", "steps": [{"step": 1, "label": "...", "file": "...", "method": "...", "detail": "..."}]}],
  "files": [{"path": "...", "layer": "...", "role": "...", "summary": "1 sentence", "methods": ["..."], "depends_on": ["..."]}],
  "method_edges": [{"from_file": "...", "from_method": "...", "to_file": "...", "to_method": "...", "relation": "calls | delegates | imports", "directed": true}]
}
```

### 3. Orchestrator (`AGENTS.md`) & Skills
- **Phase 1 (`repo-connector`)**: Connect & triage repo kind, languages, and modules.
- **Phase 2 (`code-architecture-mapper`, `workflow-tracer`)**: 1-pass `extract_repo_signals` for `<=15` meaningful files; parallel `invoke_subagent` fan-out for `>15` files.
- **Phase 3 (`knowledge-graph-builder`)**: Enforce max 6 layers, 1–4 workflows, 1-sentence file summaries, `<=45` method edges.
- **Phase 4**: Render HTML to `artifacts/<repo_id>/graph.html`.

### 4. Standalone CLI (`cli.py`) & Web UI (`app.py`)
- `cli.py`: Runs `fetch_repo_tree` + `extract_repo_signals` (top 12 files), sends **one prompt** to `gemini -p` / `agy` / `REPOLENS_CLI`, saves `artifacts/<repo_id>/graph.html` & `graph.json`, and appends to `logs/<repo_id>.log`.
- `app.py`: FastAPI UI on `127.0.0.1:8000` with `CORSMiddleware`, `POST /api/analyze`, `GET /api/history`, and `GET /api/history/{repo_id}` backed by an in-memory `REPO_MEMORY` dict.
- `docs/index.html`: Static GitHub Pages frontend that connects to local `app.py`, generates `python cli.py` commands, or loads saved `graph.html` files.

---

## Dependencies
- Python 3.10+ (`mcp`, `fastapi`, `uvicorn`, `pydantic`)
- Optional env vars for private repos: `GITHUB_TOKEN`, `AZURE_DEVOPS_PAT`
