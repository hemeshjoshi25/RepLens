---
name: repo-connector
description: >-
  Connect to any GitHub repo, Azure DevOps repo, or local folder using RepoLens MCP tools,
  triage its type (code, agent, or hybrid), and select high-signal files for analysis.
---

# Repo Connector

Use this skill in **Phase 1** of RepoLens.

## Steps

1. **Fetch the repository tree**:
   Call `fetch_repo_tree(source=..., ref=..., subpath=...)`.
   - Supported `source` formats:
     - Local folder path (e.g. `C:\path\to\repo`)
     - GitHub URL or shorthand (`https://github.com/owner/repo` or `owner/repo`, optional `/tree/branch/subpath`)
     - Azure DevOps URL (`https://dev.azure.com/org/project/_git/repo` or `https://org.visualstudio.com/project/_git/repo`)
   - For private repos, rely on `GITHUB_TOKEN` / `AZURE_DEVOPS_PAT` env vars or ask the user for a token if auth fails.
2. **Triage the repo**:
   - Note `repo_kind` (`code`, `agent`, or `hybrid`), `languages`, and `total_files`.
   - Group files into 2–6 logical areas (e.g., `Entry / CLI`, `Core Logic`, `Agents & Skills`, `MCP / Tools`, `Config`).
   - Pick the **high-signal files** (entry points, manifests like `package.json`/`pyproject.toml`/`plugin.json`, core modules, `SKILL.md`, `AGENTS.md`). Skip lockfiles, fixtures, and generated assets.
