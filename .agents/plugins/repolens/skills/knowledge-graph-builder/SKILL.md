---
name: knowledge-graph-builder
description: >-
  Synthesize repository analysis into a simple, progressive drill-down Knowledge Graph
  (Overview -> Workflows -> Files & Design -> Method Graph) and render it via render_knowledge_graph.
---

# Knowledge Graph Builder

Use this skill in **Phases 3 & 4** to ensure the Knowledge Graph is **never overwhelming** and uses **tabs + drill-down + incremental progression**.

## JSON Schema

Build a single JSON object with these keys:
- `repo_name` (string)
- `repo_kind` (`"code" | "agent" | "hybrid"`)
- `summary` (string, 1–2 sentences)
- `tech_stack` (array of strings, max 8)
- `layers`: `[{"id": "...", "name": "...", "purpose": "...", "files": ["..."]}]` (3–6 layers)
- `workflows`: `[{"id": "...", "name": "...", "steps": [{"step": 1, "label": "...", "file": "...", "method": "...", "detail": "..."}]}]` (1–4 workflows)
- `files`: `[{"path": "...", "layer": "...", "role": "...", "summary": "...", "methods": ["..."], "depends_on": ["..."]}]`
- `method_edges`: `[{"from_file": "...", "from_method": "...", "to_file": "...", "to_method": "...", "relation": "calls | delegates | imports"}]` (top 20–45 edges; skip trivial stdlib/logging calls)

## Render & Verify

1. Call `render_knowledge_graph(graph_json=..., output_path="repolens_graph.html")`.
2. Confirm `"status": "ok"` and share the clickable `file:///` link to the HTML file along with a 3-bullet executive summary.
