---
name: code-architecture-mapper
description: >-
  Analyze any codebase or agent repo (language-agnostic) to determine design layers,
  the purpose of each file, and method/component relationships.
---

# Code Architecture Mapper

Use this skill in **Phase 2** to understand how the repo is designed and what each file does.

## Steps

1. **Extract structural signals first** (saves context):
   Call `extract_repo_signals(source=..., paths=[...])` on batches of up to 25 high-signal files.
   - Review `imports`, `definitions` (classes, functions, methods, or markdown sections for agent/skill files), and `calls`.
2. **Read key files selectively**:
   Only call `read_repo_file` on entry points, orchestrators, or ambiguous modules where signals alone aren't enough.
3. **Classify into Layers & File Roles**:
   - Assign each analyzed file to a single architecture `layer` (e.g., `entry`, `orchestration`, `domain`, `tools_mcp`, `config`).
   - Write a **1-sentence plain-English `summary`** explaining *why the file exists*.
   - Record key `methods` and `depends_on` files.
   - Record high-signal `method_edges` (`from_file`, `from_method`, `to_file`, `to_method`, `relation`).
