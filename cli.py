"""RepoLens CLI Integration: 1-call CLI analyzer with per-repo logs (logs/<repo_id>.log) and artifacts (artifacts/<repo_id>/)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / ".agents" / "plugins" / "repolens" / "mcp"))
import repolens_mcp as rl  # noqa: E402

ROOT_DIR = Path(__file__).parent
LOGS_DIR = ROOT_DIR / "logs"
ARTIFACTS_DIR = ROOT_DIR / "artifacts"
LOGS_DIR.mkdir(exist_ok=True)
ARTIFACTS_DIR.mkdir(exist_ok=True)


def _slug(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", name).strip("_") or "repo"


def get_repo_logger(repo_id: str) -> logging.Logger:
    """Return a per-repo logger writing to logs/<repo_id>.log (appends/updates on re-runs)."""
    log = logging.getLogger(f"repolens.{repo_id}")
    if not log.handlers:
        log.setLevel(logging.INFO)
        log.propagate = False
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        fh = logging.FileHandler(LOGS_DIR / f"{repo_id}.log", mode="a", encoding="utf-8")
        fh.setFormatter(fmt)
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        log.addHandler(fh)
        log.addHandler(sh)
    return log


def pick_top_paths(files: list[dict], limit: int = 12) -> list[str]:
    scored = []
    for f in files:
        p = f["path"]
        low = p.lower()
        if low.endswith((".lock", ".png", ".jpg", ".svg", ".ico", ".woff", ".min.js")):
            continue
        score = 0
        if any(k in low for k in ("main", "app", "index", "cli", "server", "agent", "skill", "mcp", "readme")):
            score += 3
        if "/test" not in low and "tests/" not in low:
            score += 2
        score -= p.count("/") * 0.2
        scored.append((score, p))
    scored.sort(reverse=True)
    return [p for _, p in scored[:limit]]


def find_cli(override: str = "") -> list[str]:
    if override:
        return shlex.split(override)
    if env_cli := os.environ.get("REPOLENS_CLI", "").strip():
        return shlex.split(env_cli)
    for name in ("gemini", "agy"):
        if path := shutil.which(name):
            return [path, "-p"] if name == "gemini" else [path]
    raise RuntimeError(
        "No CLI agent found on PATH ('gemini' or 'agy'). "
        "Install Gemini CLI, set REPOLENS_CLI, or run RepoLens directly inside Antigravity."
    )


def extract_json_block(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"CLI did not return JSON. Output:\n{text[:400]}")
    return json.loads(text[start : end + 1])


def analyze_via_cli(source: str, ref: str = "", token: str = "", cli: str = "") -> dict:
    """Run 1-call CLI analysis; update logs/<repo_id>.log and artifacts/<repo_id>/ on each run."""
    tree = json.loads(rl.fetch_repo_tree(source, ref=ref, token=token))
    repo_id = _slug(tree["repo_name"])
    log = get_repo_logger(repo_id)
    log.info("=== Run started for source=%s ref=%s ===", source, ref or tree.get("ref", "default"))

    top_paths = pick_top_paths(tree["files"], limit=12)
    signals = json.loads(rl.extract_repo_signals(source, top_paths, ref=ref, token=token))

    prompt = (
        f"You are RepoLens. Analyze '{tree['repo_name']}' ({tree['repo_kind']} repo, "
        f"languages={tree['languages']}) in ONE pass from the tree and file signals below. "
        "Return ONLY valid JSON matching this schema:\n"
        '{"repo_name":"...","repo_kind":"code | agent | hybrid","summary":"1-2 sentences",'
        '"tech_stack":["..."],"layers":[{"id":"...","name":"...","purpose":"...","files":["..."]}],'
        '"workflows":[{"id":"...","name":"...","steps":[{"step":1,"label":"...","file":"...","method":"...","detail":"..."}]}],'
        '"files":[{"path":"...","layer":"...","role":"...","summary":"1 sentence","methods":["..."],"depends_on":["..."]}],'
        '"method_edges":[{"from_file":"...","from_method":"...","to_file":"...","to_method":"...","relation":"calls | delegates | imports"}]}\n'
        f"Tree paths ({tree['total_files']} total): {json.dumps([f['path'] for f in tree['files'][:80]])}\n"
        f"Key file signals: {json.dumps(signals)}"
    )

    cmd = find_cli(cli) + [prompt]
    log.info("Invoking CLI=%s (1-call mode)", cmd[0])
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        err = proc.stderr.strip() or proc.stdout.strip() or f"CLI exited with {proc.returncode}"
        log.error("CLI failed: %s", err)
        raise RuntimeError(err)

    graph = extract_json_block(proc.stdout)
    art_dir = ARTIFACTS_DIR / repo_id
    art_dir.mkdir(parents=True, exist_ok=True)

    html_path = art_dir / "graph.html"
    json_path = art_dir / "graph.json"
    stats = json.loads(rl.render_knowledge_graph(json.dumps(graph), str(html_path)))
    json_path.write_text(json.dumps(graph, indent=2), encoding="utf-8")
    html = html_path.read_text(encoding="utf-8")

    record = {
        "repo_id": repo_id,
        "repo_name": graph.get("repo_name", tree["repo_name"]),
        "source": source,
        "ref": ref or tree.get("ref", ""),
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "stats": stats,
        "artifact_dir": str(art_dir),
        "log_file": str(LOGS_DIR / f"{repo_id}.log"),
        "graph": graph,
        "html": html,
    }
    log.info("Updated artifacts=%s (layers=%s, workflows=%s, edges=%s)",
             art_dir, stats["layers"], stats["workflows"], stats["method_edges"])
    return record


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="RepoLens CLI: 1-call Knowledge Graph generator")
    p.add_argument("source", help="GitHub URL, Azure DevOps URL, or local folder path")
    p.add_argument("--cli", default="", help="CLI command override (default: gemini / agy / REPOLENS_CLI)")
    p.add_argument("--ref", default="", help="Branch/tag")
    p.add_argument("--token", default="", help="Repo token (optional)")
    args = p.parse_args()
    res = analyze_via_cli(args.source, ref=args.ref, token=args.token, cli=args.cli)
    print(json.dumps({"repo_id": res["repo_id"], "artifact_dir": res["artifact_dir"], "log_file": res["log_file"], "stats": res["stats"]}, indent=2))
