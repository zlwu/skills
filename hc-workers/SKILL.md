---
name: hc-workers
description: Run sub-tasks in parallel by delegating them to pig / Claude Code / Codex / pi terminals that hc keeps alive, each visible as a tab in the herdr GUI, while this agent stays outside hc and drives everything through the `hcs` script. Use only when the user explicitly asks to split work into parallel subagents (拆任务 / 并行 / 子任务 / swarm); never to parallelize on your own.
---

# hc workers

`hcs` runs one hc terminal per subagent, hands it a task book, waits, and collects the result. The
session appears in herdr as one space with one tab per subagent.

Command syntax, flags, the task book format and exit codes live in `hcs --help`. Run
`<this skill's directory>/scripts/hcs.py --help` before the first `hcs` call of a session, and again
whenever a flag or an error code is unclear. This file is the loop and the judgement around it.

## Before you start

- An ambiguous goal costs more than a question: ask once, then plan.
- This turn reads two things only: this file and `hcs --help`. A document a worker needs goes into
  its task book as a path, and the worker opens it.
- A write task needs a git directory; outside a repo, run read-only tasks.

## Loop

1. **Plan.** Each task gets a goal, an acceptance check and a file scope. Done when every task has
   all three and no two write tasks share a scope path; tasks that share paths run one after
   another, or each in its own `git worktree`.
2. **Open.** `hcs open <name>`. Done when it prints the session id, the root and the space.
3. **Worktrees.** One directory per parallel write task. Done when each write task has its own.
4. **Spawn** up to three at a time, task book on stdin. Done when every spawn line says
   `started=True`.
5. **Wait** once per turn: `all` while several are running, `<n>` when one is left. Done when every
   worker line shows `done` or a reason you have read. A timeout is a check-in: collect the
   workers that are already done before waiting again.
6. **Collect.** `hcs result` for the summary at the top of each result file, `hcs review` for write
   tasks. Done when every write task prints `review pass` and every out-of-scope path is in your
   notes for the report.
7. **Merge** worktree tasks that passed review: commit the worktree first, adding only in-scope
   paths, then `hcs merge`. Keep build artifacts the acceptance command leaves behind
   (`__pycache__/`, coverage output) out of the commit.
8. **Close.** `hcs close <sid>`. Done when it prints `closed`. Worktrees stay; name them.

A session usually takes four turns: open and spawn, wait, collect, close and report.

## Rules

- The control plane is `hc` and `hcs`. The herdr window is the user's to look at.
- Workers run with permissions bypassed, so `review` is the safety net: merge only what passed,
  and put every out-of-scope path in the final report.
- The result file is the answer. A worker's one-line `hc send` summary is a convenience; its
  absence is not a failure.
- Workers never prompt, so permission decisions stay out of the user's way. Report once, at the
  end: what each worker did, review outcomes, out-of-scope paths, worktrees left behind.
- `hcs close` removes exactly this session's terminals (label `hcsub=<sid>`).
- `--sandbox` confines a worker's writes to its own directory, `/tmp` and its own config folders.
  The network stays open, and a sandboxed claude asks for folder trust again on every start.

## When a worker misbehaves

- **`not-ready` or `blocked` from spawn**: `hc read <addr>` shows the screen. `hcs` handles the
  startup dialogs (folder trust, bypass notice, update prompt); anything else is yours: send one
  key at a time with `hc keys <addr> <key>`, read the screen after each, and stop when the screen
  does not confirm. Kill a worker you cannot get ready.
- **`not-ready exited code=1: …`** carries the tail of the worker's screen; read it before acting.
  pig and pi exit this way on an ambiguous model name.
- **A pi worker whose screen shows a normal TUI but never becomes ready**: that pi install lacks
  the `herdr-agent-state` extension, so hcs cannot see readiness or completion. Run that task on
  pig, claude or codex.
- **`result missing`**: the worker never wrote its file. Send one follow-up with `hcs send`, then
  wait again. Asking costs less than searching the filesystem.
- **`review fail`**: do not merge. Fix up with `hcs send` and wait again, or drop that worker's
  changes and report why.
- **Merge blocked by untracked files** in the target repo: clean or commit them there, then merge
  again. Nothing was merged, so nothing is lost.
- **Suspected irreversible side effect** (a push attempt, `rm -rf`, a global install, writes in
  `$HOME`): `hc kill <addr>` at once, then report it.
