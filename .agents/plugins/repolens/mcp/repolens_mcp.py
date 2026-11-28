"""RepoLens MCP Server: Connect to GitHub, Azure DevOps, or local repos and build progressive Knowledge Graphs."""

from __future__ import annotations

import ast
import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("repolens")

IGNORE_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "env",
    "dist", "build", ".next", "target", ".idea", ".vscode", ".pytest_cache",
    ".mypy_cache", "coverage", "bin", "obj",
}

EXT_LANG = {
    ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".jsx": "JavaScript", ".go": "Go", ".rs": "Rust", ".java": "Java",
    ".cs": "C#", ".cpp": "C++", ".c": "C", ".rb": "Ruby", ".php": "PHP",
    ".md": "Markdown", ".yaml": "YAML", ".yml": "YAML", ".json": "JSON",
    ".sh": "Shell", ".ps1": "PowerShell", ".sql": "SQL", ".html": "HTML",
}


def _http_json(url: str, headers: dict[str, str] | None = None) -> Any:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_text(url: str, headers: dict[str, str] | None = None) -> str:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _parse_source(source: str) -> dict[str, str]:
    s = source.strip()
    if os.path.isdir(s):
        return {"type": "local", "root": os.path.abspath(s), "name": os.path.basename(os.path.abspath(s))}

    # GitHub URL or owner/repo shorthand
    gh_match = re.match(r"^(?:https?://github\.com/)?([^/\s]+)/([^/\s.#]+?)(?:\.git)?(?:/tree/([^/\s]+)(?:/(.*))?)?/?$", s)
    if "github.com" in s or (re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", s) and not os.path.exists(s)):
        if gh_match:
            return {
                "type": "github",
                "owner": gh_match.group(1),
                "repo": gh_match.group(2),
                "ref": gh_match.group(3) or "",
                "subpath": gh_match.group(4) or "",
                "name": f"{gh_match.group(1)}/{gh_match.group(2)}",
            }

    # Azure DevOps: dev.azure.com/{org}/{project}/_git/{repo}
    az_match = re.match(r"^https?://dev\.azure\.com/([^/]+)/([^/]+)/_git/([^/?#]+)", s)
    if az_match:
        return {
            "type": "azure",
            "org": az_match.group(1),
            "project": az_match.group(2),
            "repo": az_match.group(3),
            "name": f"{az_match.group(2)}/{az_match.group(3)}",
        }

    # Legacy Azure DevOps: {org}.visualstudio.com/{project}/_git/{repo}
    az_legacy = re.match(r"^https?://([^.]+)\.visualstudio\.com/([^/]+)/_git/([^/?#]+)", s)
    if az_legacy:
        return {
            "type": "azure",
            "org": az_legacy.group(1),
            "project": az_legacy.group(2),
            "repo": az_legacy.group(3),
            "name": f"{az_legacy.group(2)}/{az_legacy.group(3)}",
        }

    raise ValueError(f"Unsupported repo source '{source}'. Provide a local folder path, GitHub URL/owner/repo, or Azure DevOps _git URL.")


def _gh_headers(token: str) -> dict[str, str]:
    tok = token or os.environ.get("GITHUB_TOKEN", "")
    h = {"Accept": "application/vnd.github+json", "User-Agent": "RepoLens-MCP"}
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def _az_headers(token: str) -> dict[str, str]:
    pat = token or os.environ.get("AZURE_DEVOPS_PAT", "")
    h = {"Accept": "application/json", "User-Agent": "RepoLens-MCP"}
    if pat:
        b64 = base64.b64encode(f":{pat}".encode("utf-8")).decode("ascii")
        h["Authorization"] = f"Basic {b64}"
    return h


def _detect_repo_kind(paths: list[str]) -> str:
    lower = [p.lower() for p in paths]
    agent_markers = ("skill.md", "mcp_config.json", "agents.md", "plugin.json", "langgraph", "crewai", "autogen")
    has_agent = any(any(m in p for m in agent_markers) or "/agents/" in p or "/skills/" in p for p in lower)
    has_code = any(p.endswith((".py", ".js", ".ts", ".go", ".java", ".cs", ".rs", ".rb", ".php")) for p in lower)
    if has_agent and has_code:
        return "hybrid"
    if has_agent:
        return "agent"
    return "code"


@mcp.tool()
def fetch_repo_tree(source: str, ref: str = "", subpath: str = "", token: str = "", max_files: int = 250) -> str:
    """Connect to a GitHub, Azure DevOps, or local folder repo and return its file tree, languages, and repo kind."""
    info = _parse_source(source)
    files: list[dict[str, Any]] = []
    effective_ref = ref or info.get("ref", "")
    effective_sub = (subpath or info.get("subpath", "")).strip("/")

    if info["type"] == "local":
        root = Path(info["root"])
        scan_root = root / effective_sub if effective_sub else root
        for dirpath, dirnames, filenames in os.walk(scan_root):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
            for fn in sorted(filenames):
                full = Path(dirpath) / fn
                rel = full.relative_to(root).as_posix()
                files.append({"path": rel, "size": full.stat().st_size})
        effective_ref = "local"

    elif info["type"] == "github":
        headers = _gh_headers(token)
        if not effective_ref:
            meta = _http_json(f"https://api.github.com/repos/{info['owner']}/{info['repo']}", headers)
            effective_ref = meta.get("default_branch", "main")
        tree = _http_json(
            f"https://api.github.com/repos/{info['owner']}/{info['repo']}/git/trees/{urllib.parse.quote(effective_ref)}?recursive=1",
            headers,
        )
        for item in tree.get("tree", []):
            if item.get("type") == "blob":
                p = item["path"]
                if any(part in IGNORE_DIRS for part in p.split("/")):
                    continue
                if effective_sub and not p.startswith(effective_sub + "/") and p != effective_sub:
                    continue
                files.append({"path": p, "size": item.get("size", 0)})

    elif info["type"] == "azure":
        headers = _az_headers(token)
        ver = f"&versionDescriptor.version={urllib.parse.quote(effective_ref)}" if effective_ref else ""
        scope = f"&scopePath={urllib.parse.quote('/' + effective_sub)}" if effective_sub else ""
        url = (
            f"https://dev.azure.com/{info['org']}/{info['project']}/_apis/git/repositories/"
            f"{info['repo']}/items?recursionLevel=Full{scope}{ver}&api-version=7.1"
        )
        data = _http_json(url, headers)
        for item in data.get("value", []):
            if not item.get("isFolder"):
                p = item["path"].lstrip("/")
                if any(part in IGNORE_DIRS for part in p.split("/")):
                    continue
                files.append({"path": p, "size": 0})
        effective_ref = effective_ref or "default"

    lang_counts = Counter(EXT_LANG.get(Path(f["path"]).suffix.lower(), "Other") for f in files)
    all_paths = [f["path"] for f in files]
    return json.dumps({
        "source_type": info["type"],
        "repo_name": info["name"],
        "ref": effective_ref,
        "repo_kind": _detect_repo_kind(all_paths),
        "total_files": len(files),
        "truncated": len(files) > max_files,
        "languages": dict(lang_counts.most_common(12)),
        "files": files[:max_files],
    }, indent=2)


def _read_single_file(info: dict[str, str], path: str, ref: str, token: str) -> str:
    clean_path = path.lstrip("/")
    if info["type"] == "local":
        return (Path(info["root"]) / clean_path).read_text(encoding="utf-8", errors="replace")
    if info["type"] == "github":
        branch = ref or info.get("ref") or "HEAD"
        url = f"https://api.github.com/repos/{info['owner']}/{info['repo']}/contents/{urllib.parse.quote(clean_path)}?ref={urllib.parse.quote(branch)}"
        data = _http_json(url, _gh_headers(token))
        if isinstance(data, dict) and data.get("encoding") == "base64":
            return base64.b64decode(data["content"]).decode("utf-8", errors="replace")
        return _http_text(data["download_url"], _gh_headers(token))
    if info["type"] == "azure":
        ver = f"&versionDescriptor.version={urllib.parse.quote(ref)}" if ref else ""
        url = (
            f"https://dev.azure.com/{info['org']}/{info['project']}/_apis/git/repositories/"
            f"{info['repo']}/items?path={urllib.parse.quote('/' + clean_path)}{ver}&includeContent=true&api-version=7.1"
        )
        data = _http_json(url, _az_headers(token))
        return data.get("content", "")
    raise ValueError("Unsupported source type")


@mcp.tool()
def read_repo_file(source: str, path: str, ref: str = "", token: str = "", max_lines: int = 250) -> str:
    """Read a specific file from a GitHub, Azure DevOps, or local repo with line numbers."""
    info = _parse_source(source)
    text = _read_single_file(info, path, ref, token)
    lines = text.splitlines()
    shown = lines[:max_lines]
    numbered = "\n".join(f"{i + 1}: {line}" for i, line in enumerate(shown))
    if len(lines) > max_lines:
        numbered += f"\n... [truncated: {len(lines) - max_lines} more lines]"
    return numbered


def _extract_python_signals(text: str) -> dict[str, Any]:
    tree = ast.parse(text)
    imports, defs, calls = [], [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kind = "class" if isinstance(node, ast.ClassDef) else "func"
            defs.append({"name": node.name, "kind": kind, "line": node.lineno})
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                calls.append(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                calls.append(node.func.attr)
    return {"imports": sorted(set(imports))[:25], "definitions": defs[:40], "calls": sorted(set(calls))[:40]}


def _extract_generic_signals(text: str, ext: str) -> dict[str, Any]:
    imports = re.findall(r"(?:import\s+.*?from\s+['\"]([^'\"]+)['\"]|require\(['\"]([^'\"]+)['\"]\)|#include\s+[<\"]([^>\"]+)[>\"])", text)
    flat_imports = sorted({m for tup in imports for m in tup if m})[:25]
    defs = []
    if ext == ".md":
        for i, line in enumerate(text.splitlines(), 1):
            if line.startswith(("# ", "## ")):
                defs.append({"name": line.lstrip("# ").strip(), "kind": "section", "line": i})
    else:
        for pat in (
            r"(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_]\w*)",
            r"(?:class|interface|struct|type)\s+([A-Za-z_]\w*)",
            r"(?:def|func|fn)\s+([A-Za-z_]\w*)",
            r"const\s+([A-Za-z_]\w*)\s*=\s*(?:async\s*)?\(",
        ):
            for m in re.finditer(pat, text):
                defs.append({"name": m.group(1), "kind": "symbol", "line": text[:m.start()].count("\n") + 1})
    calls = sorted(set(re.findall(r"\b([A-Za-z_]\w{2,})\s*\(", text)))[:35]
    return {"imports": flat_imports, "definitions": defs[:40], "calls": calls}


@mcp.tool()
def extract_repo_signals(source: str, paths: list[str], ref: str = "", token: str = "") -> str:
    """Extract imports, symbols/methods/sections, and calls from up to 25 repo files (language & agent-repo agnostic)."""
    info = _parse_source(source)
    results = []
    for p in paths[:25]:
        try:
            text = _read_single_file(info, p, ref, token)
            ext = Path(p).suffix.lower()
            sig = _extract_python_signals(text) if ext == ".py" else _extract_generic_signals(text, ext)
            results.append({"path": p, "lines": len(text.splitlines()), **sig})
        except Exception as exc:
            results.append({"path": p, "error": str(exc)})
    return json.dumps(results, indent=2)


@mcp.tool()
def render_knowledge_graph(graph_json: str, output_path: str = "repolens_graph.html") -> str:
    """Render a progressive, tabbed, drill-down interactive HTML Knowledge Graph from structured RepoLens JSON."""
    data = json.loads(graph_json)
    safe_json = json.dumps(data).replace("</", "<\\/")
    title = data.get("repo_name", "Repository")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>RepoLens — {title}</title>
<style>
  :root {{
    --bg: #0b1020; --surface: #131a2e; --card: #1a233d; --border: #2a365c;
    --text: #e6ecff; --muted: #9aa7cc; --accent: #6366f1; --accent2: #22d3ee; --ok: #34d399;
  }}
  @media (prefers-color-scheme: light) {{
    :root {{
      --bg: #f8fafc; --surface: #ffffff; --card: #f1f5f9; --border: #cbd5e1;
      --text: #0f172a; --muted: #475569; --accent: #4f46e5; --accent2: #0891b2; --ok: #059669;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); }}
  header {{ padding: 16px 24px; background: var(--surface); border-bottom: 1px solid var(--border); display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; }}
  .badge {{ font-size: 12px; padding: 3px 10px; border-radius: 999px; background: var(--card); border: 1px solid var(--border); color: var(--accent2); }}
  .tabs {{ display: flex; gap: 8px; padding: 12px 24px; background: var(--surface); border-bottom: 1px solid var(--border); overflow-x: auto; }}
  .tab {{ padding: 8px 14px; border-radius: 8px; border: 1px solid var(--border); background: transparent; color: var(--muted); cursor: pointer; font-weight: 600; font-size: 13px; }}
  .tab.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
  main {{ max-width: 1200px; margin: 0 auto; padding: 20px 24px; }}
  .panel {{ display: none; }} .panel.active {{ display: block; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 14px; }}
  .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 14px; cursor: pointer; transition: border-color .15s; }}
  .card:hover {{ border-color: var(--accent); }}
  .muted {{ color: var(--muted); font-size: 13px; }}
  .pill {{ display: inline-block; font-size: 11px; padding: 2px 8px; border-radius: 6px; background: var(--card); border: 1px solid var(--border); margin: 2px 4px 2px 0; }}
  .step {{ display: flex; gap: 14px; align-items: flex-start; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 12px 16px; margin-bottom: 10px; }}
  .step-num {{ min-width: 28px; height: 28px; border-radius: 50%; background: var(--accent); color: #fff; display: grid; place-items: center; font-weight: 700; font-size: 13px; }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 16px; }}
  input, select {{ padding: 8px 12px; border-radius: 8px; border: 1px solid var(--border); background: var(--surface); color: var(--text); font-size: 13px; }}
  .split {{ display: grid; grid-template-columns: 1fr 340px; gap: 16px; }}
  @media (max-width: 860px) {{ .split {{ grid-template-columns: 1fr; }} }}
  .drawer {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 16px; position: sticky; top: 16px; height: fit-content; }}
  .wf-split {{ display: grid; grid-template-columns: 1fr 1.1fr; gap: 16px; align-items: start; }}
  @media (max-width: 900px) {{ .wf-split {{ grid-template-columns: 1fr; }} }}
  .wf-table {{ width: 100%; border-collapse: collapse; background: var(--surface); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; font-size: 13px; }}
  .wf-table th, .wf-table td {{ padding: 10px 12px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }}
  .wf-table th {{ background: var(--card); color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: .04em; }}
  .wf-table tr:last-child td {{ border-bottom: none; }}
  svg {{ width: 100%; height: 520px; background: var(--surface); border: 1px solid var(--border); border-radius: 12px; }}
</style>
</head>
<body>
<header>
  <div>
    <h2 style="margin:0 0 4px 0;">RepoLens: <span id="repoTitle"></span></h2>
    <div id="repoSummary" class="muted"></div>
  </div>
  <div id="techBadges"></div>
</header>
<nav class="tabs">
  <button class="tab active" data-tab="overview">1. Overview &amp; Layers</button>
  <button class="tab" data-tab="workflows">2. Workflows</button>
  <button class="tab" data-tab="files">3. Files &amp; Design</button>
  <button class="tab" data-tab="methods">4. Method Graph</button>
</nav>
<main>
  <section id="overview" class="panel active">
    <p class="muted" style="margin-top:0;">Start here: click any architecture layer below to drill down into its files.</p>
    <div id="layersGrid" class="grid"></div>
  </section>
  <section id="workflows" class="panel">
    <div class="controls">
      <select id="wfSelect"></select>
    </div>
    <div class="wf-split">
      <div id="wfSteps"></div>
      <div id="wfTableWrap"></div>
    </div>
  </section>
  <section id="files" class="panel">
    <div class="controls">
      <input id="fileSearch" placeholder="Search file or purpose..." style="flex:1;min-width:200px;" />
      <select id="layerFilter"><option value="">All Layers</option></select>
    </div>
    <div class="split">
      <div id="filesGrid" class="grid"></div>
      <aside id="fileDrawer" class="drawer"><div class="muted">Click a file card to inspect its role, methods, and dependencies.</div></aside>
    </div>
  </section>
  <section id="methods" class="panel">
    <div class="controls">
      <input id="edgeFilter" placeholder="Filter by method or file..." style="flex:1;min-width:200px;" />
      <span class="badge">Directed: solid &rarr; (caller &rarr; callee)</span>
      <span class="badge">Undirected: dashed ---</span>
      <span id="edgeCount" class="badge"></span>
    </div>
    <svg id="graphSvg" viewBox="0 0 960 520"></svg>
  </section>
</main>
<script>
const G = {safe_json};
document.getElementById('repoTitle').textContent = G.repo_name || 'Repository';
document.getElementById('repoSummary').textContent = G.summary || '';
const tb = document.getElementById('techBadges');
if (G.repo_kind) tb.innerHTML += `<span class="badge">${{G.repo_kind}} repo</span> `;
(G.tech_stack || []).forEach(t => tb.innerHTML += `<span class="pill">${{t}}</span>`);

function switchTab(id) {{
  document.querySelectorAll('.tab').forEach(b => b.classList.toggle('active', b.dataset.tab === id));
  document.querySelectorAll('.panel').forEach(p => p.classList.toggle('active', p.id === id));
  if (id === 'methods') drawGraph();
}}
document.querySelectorAll('.tab').forEach(b => b.onclick = () => switchTab(b.dataset.tab));

// 1. Overview Layers
const lg = document.getElementById('layersGrid');
const lf = document.getElementById('layerFilter');
(G.layers || []).forEach(layer => {{
  lf.innerHTML += `<option value="${{layer.id}}">${{layer.name}}</option>`;
  const c = document.createElement('div');
  c.className = 'card';
  c.innerHTML = `<h3 style="margin:0 0 6px 0;">${{layer.name}}</h3><p class="muted">${{layer.purpose || ''}}</p><div>${{(layer.files || []).slice(0, 6).map(f => `<span class="pill">${{f}}</span>`).join('')}}</div>`;
  c.onclick = () => {{ lf.value = layer.id; renderFiles(); switchTab('files'); }};
  lg.appendChild(c);
}});

// 2. Workflows
const wfSelect = document.getElementById('wfSelect');
const wfSteps = document.getElementById('wfSteps');
const wfTableWrap = document.getElementById('wfTableWrap');
(G.workflows || []).forEach((w, i) => wfSelect.innerHTML += `<option value="${{i}}">${{w.name}}</option>`);
function renderWorkflow() {{
  const wf = (G.workflows || [])[wfSelect.value || 0];
  if (!wf) {{ wfSteps.innerHTML = '<p class="muted">No workflows mapped.</p>'; wfTableWrap.innerHTML = ''; return; }}
  const steps = wf.steps || [];
  wfSteps.innerHTML = steps.map(s => `
    <div class="step">
      <div class="step-num">${{s.step}}</div>
      <div>
        <div style="font-weight:600;">${{s.label}}</div>
        <div class="muted">${{s.detail || ''}}</div>
        <div style="margin-top:4px;">${{s.file ? `<span class="pill">${{s.file}}</span>` : ''}}${{s.method ? `<span class="pill">${{s.method}}()</span>` : ''}}</div>
      </div>
    </div>`).join('');
  wfTableWrap.innerHTML = `
    <table class="wf-table">
      <thead><tr><th>#</th><th>Stage</th><th>File</th><th>Method</th><th>Next &rarr;</th></tr></thead>
      <tbody>
        ${{steps.map((s, idx) => `
          <tr>
            <td><strong>${{s.step}}</strong></td>
            <td>${{s.label}}</td>
            <td><span class="pill">${{(s.file || '-').split('/').pop()}}</span></td>
            <td><code>${{s.method ? s.method + '()' : '-'}}</code></td>
            <td class="muted">${{idx < steps.length - 1 ? '&darr; ' + steps[idx + 1].label : 'End'}}</td>
          </tr>`).join('')}}
      </tbody>
    </table>`;
}}
wfSelect.onchange = renderWorkflow; renderWorkflow();

// 3. Files & Design
function renderFiles() {{
  const q = document.getElementById('fileSearch').value.toLowerCase();
  const lid = lf.value;
  const grid = document.getElementById('filesGrid');
  grid.innerHTML = '';
  (G.files || []).filter(f => (!lid || f.layer === lid) && (!q || (f.path + f.summary + f.role).toLowerCase().includes(q))).forEach(f => {{
    const c = document.createElement('div');
    c.className = 'card';
    c.innerHTML = `<div style="font-weight:600;word-break:break-all;">${{f.path}}</div><div class="badge" style="margin:6px 0;">${{f.role || f.layer || 'module'}}</div><p class="muted" style="margin:4px 0 0 0;">${{f.summary || ''}}</p>`;
    c.onclick = () => {{
      document.getElementById('fileDrawer').innerHTML = `
        <h3 style="margin-top:0;word-break:break-all;">${{f.path}}</h3>
        <p class="muted">${{f.summary || ''}}</p>
        <h4>Methods / Symbols</h4><div>${{(f.methods || []).map(m => `<span class="pill">${{m}}</span>`).join('') || '<span class="muted">None</span>'}}</div>
        <h4>Depends On</h4><div>${{(f.depends_on || []).map(d => `<span class="pill">${{d}}</span>`).join('') || '<span class="muted">None</span>'}}</div>`;
    }};
    grid.appendChild(c);
  }});
}}
document.getElementById('fileSearch').oninput = renderFiles;
lf.onchange = renderFiles; renderFiles();

// 4. Method Graph
function drawGraph() {{
  const svg = document.getElementById('graphSvg');
  const q = document.getElementById('edgeFilter').value.toLowerCase();
  const edges = (G.method_edges || []).filter(e => !q || JSON.stringify(e).toLowerCase().includes(q)).slice(0, 45);
  document.getElementById('edgeCount').textContent = `${{edges.length}} relationships shown`;
  const nodesMap = new Map();
  edges.forEach(e => {{
    const a = `${{e.from_file}}::${{e.from_method}}`, b = `${{e.to_file}}::${{e.to_method}}`;
    if (!nodesMap.has(a)) nodesMap.set(a, {{ id: a, label: e.from_method, sub: e.from_file.split('/').pop() }});
    if (!nodesMap.has(b)) nodesMap.set(b, {{ id: b, label: e.to_method, sub: e.to_file.split('/').pop() }});
  }});
  const nodes = [...nodesMap.values()];
  const cx = 480, cy = 260, rx = 360, ry = 195;
  nodes.forEach((n, i) => {{
    const ang = (2 * Math.PI * i) / Math.max(nodes.length, 1);
    n.x = cx + rx * Math.cos(ang); n.y = cy + ry * Math.sin(ang);
  }});
  let out = `<defs><marker id="arr" markerWidth="10" markerHeight="10" refX="9" refY="3.5" orient="auto"><path d="M0,0 L0,7 L9,3.5 z" fill="var(--accent2)"/></marker></defs>`;
  edges.forEach(e => {{
    const a = nodesMap.get(`${{e.from_file}}::${{e.from_method}}`), b = nodesMap.get(`${{e.to_file}}::${{e.to_method}}`);
    if (!a || !b) return;
    const dx = b.x - a.x, dy = b.y - a.y;
    const dist = Math.hypot(dx, dy) || 1;
    // Clip line to node box boundary (half-width 66, half-height 20) so arrowheads are never hidden behind boxes
    const s1 = Math.min(66 / (Math.abs(dx) || 1e-6), 20 / (Math.abs(dy) || 1e-6));
    const x1 = a.x + dx * Math.min(s1, 0.45), y1 = a.y + dy * Math.min(s1, 0.45);
    const x2 = b.x - dx * Math.min(s1, 0.45), y2 = b.y - dy * Math.min(s1, 0.45);
    const directed = e.directed !== false && e.relation !== 'related';
    const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
    if (directed) {{
      out += `<line x1="${{x1}}" y1="${{y1}}" x2="${{x2}}" y2="${{y2}}" stroke="var(--accent2)" stroke-width="1.8" stroke-opacity="0.75" marker-end="url(#arr)" />`;
    }} else {{
      out += `<line x1="${{x1}}" y1="${{y1}}" x2="${{x2}}" y2="${{y2}}" stroke="var(--muted)" stroke-width="1.5" stroke-dasharray="5 4" />`;
    }}
    if (e.relation && dist > 90) {{
      out += `<text x="${{mx}}" y="${{my - 4}}" text-anchor="middle" fill="var(--muted)" font-size="9">${{e.relation}}</text>`;
    }}
  }});
  nodes.forEach(n => {{
    out += `<g transform="translate(${{n.x}},${{n.y}})"><rect x="-64" y="-18" width="128" height="36" rx="8" fill="var(--card)" stroke="var(--accent)" /><text y="-2" text-anchor="middle" fill="var(--text)" font-size="11" font-weight="600">${{n.label.slice(0,18)}}</text><text y="12" text-anchor="middle" fill="var(--muted)" font-size="9">${{n.sub.slice(0,20)}}</text></g>`;
  }});
  svg.innerHTML = out;
}}
document.getElementById('edgeFilter').oninput = drawGraph;
</script>
</body>
</html>"""

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return json.dumps({"status": "ok", "output_path": str(out.resolve()), "layers": len(data.get("layers", [])), "workflows": len(data.get("workflows", [])), "files": len(data.get("files", [])), "method_edges": len(data.get("method_edges", []))})


if __name__ == "__main__":
    mcp.run()
