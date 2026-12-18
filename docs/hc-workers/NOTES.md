# hc-workers notes

Facts and decisions the code does not show. Everything here was verified on 2026-12-11 with
hc 0.1.23 (herdr-core), macOS 27.2.1, claude 2.1.340, codex 0.174.0, pig v0.9.0+1.7.0, pi 1.9.1;
Antigravity CLI (agy 1.6.0) and DeepSeek Harness (dsh 0.3.0-rc.4 ACP profile via bundled `dsh-tty`) were verified on 2026-12-18 with hc 0.1.23.
Re-verify before relying on a row: hc and the agents change.

## Non-goals (v1)

- Swarm: workers do not talk to each other and do not spawn workers.
- `herdr-app` as a control plane: the orchestrator runs `hc` and `hcs` only.
- Templates, or any write under `~/.config/herdr-*`.
- Asking the user to approve a worker's permission request.
- Long-lived cross-machine workers and worktree lifecycle management: orca's job.

## Decisions

- The orchestrator runs outside hc and drives `hcs`; every worker is a child of one root terminal.
- One unique session id per run; `close` deletes the root and its workers. Nothing is detected or
  reclaimed: a session left by a crashed orchestrator stays until someone closes it.
- Workers run with permissions bypassed. The orchestrator reviews scope, acceptance command and
  result file after the fact, and kills a worker on a suspected irreversible side effect.
- A worker's `cwd` is required; the agent defaults to pig. `--model` and `--effort` reach the agent
  only when given.
- A worker's one-line summary (`hc send` to the root) is best effort; the result file is the answer.

## Verified facts

| Fact | Evidence |
|---|---|
| claude, codex, pig, pi, agy and dsh (via `dsh-tty`) report OSC 7501 status (idle / working / done / blocked / error) | tested |
| pi reports it through the pi extension `herdr-agent-state`; without it hcs cannot see readiness or done | tested |
| pig and pi exit at startup on an ambiguous `--model`; `provider/model` resolves it | tested |
| A positional prompt works for claude and pig, queues behind claude's trust dialog, and is silently dropped by codex | tested twice |
| `hc send` is dropped while a startup dialog is up (`started:false`, `not_started`) | tested |
| `hc run` options written after the program are passed to it (claude exits 1, codex exits 2) | tested |
| A worker with a parent dies with it; killing the root ends every worker | tested |
| Outside hc, `hc wait --children all\|any <root>` and `hc events --children-of <root>` work; a child's `hc send <root>` lands in the root's stdin | tested |
| pig has no per-tool approval, only a project-trust gate that `--approve` skips; its docs say it is not a sandbox | pig `security.md` |
| claude: `--dangerously-skip-permissions`; codex: `--no-daemon` plus `--dangerously-bypass-approvals-and-sandbox` | `--help`, tested |
| agy: `--no-server --dangerously-skip-permissions` plus session-only `--settings` (`trustedWorkspaces`, `allowNonWorkspaceAccess`, `artifactReviewPolicy`, `agentMode`, `enableTerminalSandbox: false`, `editorMode`, `showFeedbackSurvey: false`) | `--help`, schema, tested |
| agy `--settings` skips the workspace-trust dialog without modifying `~/.gemini/antigravity-cli/settings.json`, including under `--sandbox` | tested |
| agy accepts `--model` and `--effort`; an unrecognized `--model` does not exit at startup (stays `idle` on fallback) | tested |
| `dsh` ships no TUI profile (`headless` is one-shot); `dsh-tty` (bundled at `hc-workers/scripts/dsh-tty`) bridges `dsh --profile acp` over JSON-RPC stdio into an `hc` terminal with OSC 7501 (`idle` / `working` / `done` / `error`), OSC 2 title, bracketed paste, and `Ctrl+C` -> `session/cancel` (`hcs` invokes `dsh-tty` from `PATH` like the other agents) | `--help`, tested |
| `dsh-tty --dangerously-skip-permissions` sets `DSH_PERMISSION_MODE=danger-full-access` and auto-approves ACP `session/request_permission` with `allow-once`, without modifying `~/.dsh/profiles/acp/cordis.patch.yml` | tested |
| `dsh-tty` validates `--model` (`provider/model` or unambiguous model id) and `--effort` (`reasoning_effort`) via ACP `session/set_config_option` and exits non-zero at startup on unknown/ambiguous values | tested |
| With those flags, file writes and shell commands run without approval prompts | tested |
| claude shows a folder-trust dialog per new directory, and sometimes a bypass notice; each takes `down`, a screen check, then `enter` | tested |
| One `hc keys down enter` call on a claude dialog selects "No, exit" and kills the agent | tested |
| codex shows an update dialog on every start; `-c check_for_update_on_startup=false` removes it | tested |
| codex shows a folder-trust dialog per new directory, cursor on "Trust and continue"; `enter` accepts | tested |
| Accepting a trust dialog records that directory in `~/.claude.json` or `~/.codex/config.toml` | tested |
| `sandbox-exec` with `deny file-write*` and an allowlist blocks writes outside it; claude, codex and pig start and work under it | tested |
| `sandbox-exec` works with agy when `{home}/.gemini` is in the allowlist and `enableTerminalSandbox` is `false` (preventing nested `sandbox-exec`) | tested |
| `sandbox-exec` works with dsh when `{home}/.dsh` is in the allowlist and `DSH_PERMISSION_MODE=danger-full-access` prevents nested `sandbox-exec` | tested |
| Under the sandbox, claude's trust cannot persist (`~/.claude.json` needs a write to `$HOME`), so the trust dialog returns on every start | tested |
| The sandbox allowlist covers all of `/private/tmp`, and the network stays open: agents need it for their models | tested |
| An unknown `herdr.space=<id>` label creates a space named after the root's cwd; each worker gets its own tab and the root's tab shows the worker tree | tested |
| The GUI adopts new terminals with a delay, and a worker without a label or pane stays hidden | tested, `herdr-app --skill` |
| `kill` + `rm` removes a worker's tab; removing the last terminal removes the space | tested |
| Tab names are numbers; the tab title is the agent's terminal title (pig `--name` and dsh-tty `--name`, codex and claude after the first message, agy via its `title` setting — empty if overridden externally) | tested |
| Three workers in parallel finish under one `hc wait --children all <root>` | tested |

## Limits and risks

- Bypassed permissions leave blind spots a later diff cannot see: network exfiltration, writes
  outside the worktree, deleted untracked files, global installs. Worktrees, a `pre-push` hook and
  the review step narrow it; `--sandbox` restricts writes only.
- Gate key sequences are fragile: a TUI change breaks them, so a key is sent only after the screen
  confirms it.
- Screens are for diagnosis only; a TUI layout change makes `hc read` unreliable, which is why
  results travel in files.
- The root is a single point: killing it takes every worker with it.
- A session costs three or four agents' tokens, so it is triggered explicitly.
