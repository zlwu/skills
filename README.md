# hc-workers

An agent skill for delegating sub-tasks to other coding agents, each running as a real terminal
that stays alive and can be watched, attached to and steered by a person.

`hcs` (the script in this skill) starts one `hc` terminal per sub-task, delivers a task book,
waits, and collects the result. In the herdr GUI the session appears as one space with one tab per
worker. The orchestrating agent stays outside hc and drives everything through `hcs`.

Workers can be pig, pi, Claude Code, Codex, Antigravity CLI (agy) or DeepSeek Harness (dsh). They run with permissions bypassed; the orchestrator
reviews scope, acceptance and results before merging anything.

## Requirements

- `hc` (herdr-core) 0.1.23 or later on PATH. The herdr GUI is optional.
- `python3` (standard library only).
- At least one worker agent on PATH: `pig`, `pi`, `claude`, `codex`, `agy` or `dsh-tty` (with `dsh` on PATH; e.g. link `hc-workers/scripts/dsh-tty` into `~/.local/bin/dsh-tty`).
- Workers reach their models over the network. `--sandbox` restricts where a worker can write, not
  its network access.

## Install

```
npx skills add zlwu/skills --skill hc-workers
```

or link the skill folder into an agent's skills directory:

```
ln -s "$PWD/hc-workers" ~/.agents/skills/hc-workers
```

pig and pi read `~/.agents/skills/`, Claude Code reads `~/.claude/skills/`, Codex reads
`~/.codex/skills/`, Antigravity CLI reads `~/.gemini/config/skills/` (plus workspace `.agents/skills/`),
and DeepSeek Harness reads `~/.dsh/skills/`.

## Use

Ask your agent to split work into parallel sub-tasks (拆任务 / 并行 / 子任务 / swarm). Skill
triggers and judgement live in `hc-workers/SKILL.md`; the self-contained workflow and command
reference live in `hc-workers/scripts/hcs --help`.

## Development

`docs/hc-workers/NOTES.md` holds the decisions and the verified facts behind it, `AGENTS.md` holds
the working rules for this repository. Neither is part of the installed skill.

## License

MIT
