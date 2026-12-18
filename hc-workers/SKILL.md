---
name: hc-workers
description: Run sub-tasks in parallel by delegating them to pig / Claude Code / Codex / pi / agy / dsh terminals that hc keeps alive, each visible as a tab in the herdr GUI, while this agent stays outside hc and drives everything through the `hcs` script. Use only when the user explicitly asks to split work into parallel subagents (拆任务 / 并行 / 子任务 / swarm); never to parallelize on your own.
---

# hc workers

Drive parallel subagent terminals through `<this skill's directory>/scripts/hcs`. Each session
appears in herdr as one space with one tab per worker; leave the GUI for the user to watch.

## First step

Run `<this skill's directory>/scripts/hcs --help` before your first `hcs` call. It is the single
source of truth for the workflow, commands, flags, task book format, and failure recovery.

## Judgement

- **Clarify before spawning:** an ambiguous goal costs more than a question — ask once, then plan.
- **Keep orchestrator context light:** on the first turn read only this file and `hcs --help`;
  pass file paths in the task book and let workers read them.
- **Report once, at the end:** workers run unattended without prompting the user. Report after
  `hcs close`: what each worker did, review outcomes, any out-of-scope paths, and worktrees left
  behind.
