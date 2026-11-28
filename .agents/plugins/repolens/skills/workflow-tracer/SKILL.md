---
name: workflow-tracer
description: >-
  Trace end-to-end execution workflows through code or agent repositories, from entry points
  through methods, agents, and tools to final outputs.
---

# Workflow Tracer

Use this skill in **Phase 2** to map how control and data flow through the repository.

## Steps

1. **Locate Entry Points**:
   - **Code repos**: `main`, CLI handlers, HTTP routes/controllers, event consumers, DAGs.
   - **Agent repos**: `AGENTS.md` / orchestrator prompts, `SKILL.md` triggers, MCP tool handlers, graph/crew definitions.
2. **Trace 1 to 4 Core Workflows**:
   - Follow calls/delegations step-by-step from input -> processing -> external/tool calls -> output.
   - Use `read_repo_file` on entry points to verify exact method names and order.
3. **Format as Progressive Steps**:
   - Each workflow has `id`, `name`, and ordered `steps` (`step`, `label`, `file`, `method`, `detail`).
   - Keep each step to 1 crisp line so a newcomer can follow the flow in under 30 seconds.
