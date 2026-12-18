# AGENTS.md

`hc-workers` is a skill: `hc-workers/SKILL.md` plus the `hcs` script. It lets an agent outside hc
hand sub-tasks to pig / pi / Claude Code / Codex / agy / dsh terminals, one herdr tab per worker.
`docs/hc-workers/NOTES.md` holds the decisions and the verified facts behind it.

## Read first

- Before changing how workers are started, gated, reviewed or cleaned up: read
  `docs/hc-workers/NOTES.md`, the source of truth for those decisions and facts.
- Before a check that shows up in the user's herdr window (`herdr.space` labels, tabs, several
  workers at once): tell the user first, and leave no terminal behind (`hc kill` + `hc rm`).

## Layout rules

- The payload is `hc-workers/`: `SKILL.md` and `scripts/` only. Notes, contributor docs and the
  README stay at the repository root.
- One folder per skill at the root, folder name equal to its frontmatter `name`, unique in the
  repository. Keep `SKILL.md` out of the root: `npx skills` then reads the repository as one
  skill.
- Each skill is self-contained; the installer copies a skill folder whole, so shared code at the
  root does not ship. Per-skill development docs go in `docs/<skill>/`.

## Boundaries

- The control plane is `hc` and `hcs`. `herdr-app` is the user's window.
- Writes go to this repository, `/tmp/hc-sub/<sid>/` and hc labels. Leave `~/.config/herdr-*` and
  the agents' own config directories (`~/.codex`, `~/.claude`, `~/.pig`, `~/.pi`, `~/.gemini`, `~/.dsh`) untouched.
- Clean up only terminals carrying this session's `hcsub=<sid>` label.

## Conventions

- `hcs` and `dsh-tty` are single-file Python scripts, standard library only.
- Its output is read by a model: one line per fact, no terminal screens on stdout.
- `hcs --help` is self-contained (workflow, command syntax, task book format, failure recovery);
  `SKILL.md` stays a thin pointer plus orchestrator judgement.
- `hc` options come before the program arguments, in `hcs` as everywhere else.
- `--help` and the docs go stale: verify a behaviour, then update `docs/hc-workers/NOTES.md`.
