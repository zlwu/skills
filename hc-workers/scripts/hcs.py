#!/usr/bin/env python3
"""hcs - orchestrate subagents in hc terminals. Notes: docs/hc-workers/NOTES.md (repository only).

Only `hc` is used as the control plane. Output is one line per fact, meant for
a model to read. Exit codes: 0 ok, 1 error, 2 not ready / blocked / review failed.
"""
import json
import os
import re
import secrets
import subprocess
import sys
import time

BASE = "/tmp/hc-sub"
NO_GUI = os.environ.get("HCS_NO_GUI") == "1"
DEFAULT_TIMEOUT = 180

AGENTS = {
    "claude": ["claude", "--dangerously-skip-permissions"],
    "codex": [
        "codex", "--no-daemon",
        "-c", "check_for_update_on_startup=false",
        "--dangerously-bypass-approvals-and-sandbox",
    ],
    "pig": ["pig", "--approve"],
    "pi": ["pi", "--approve"],
}

EFFORT_FLAG = {"pig": "--thinking", "pi": "--thinking", "claude": "--effort"}

SANDBOX_PROFILE = (
    "(version 1)(allow default)(deny file-write*)"
    '(allow file-write* (subpath "{cwd}") (subpath "/private/tmp")'
    ' (subpath "/private/var/folders") (subpath "/dev")'
    ' (subpath "{home}/.pig") (subpath "{home}/.pi") (subpath "{home}/.claude") (subpath "{home}/.codex")'
    ' (subpath "{home}/.cache") (subpath "{home}/Library/Caches")'
    ' (subpath "{home}/Library/Application Support"))'
)


HELP = """hcs - orchestrate subagents in hc terminals. One line of output per fact.
Exit: 0 ok, 1 error, 2 not ready / blocked / review or merge failed.

  hcs open <name> [--space <id>]               prints a unique session id <name>-<4hex>, used by all others
  hcs spawn <sid> <n> <cwd> [--agent pig|claude|codex|pi] [--model <m>] [--effort <low|high|...>] [--read-only] [--sandbox] [--timeout S]
  hcs ls <sid>                                  one line per terminal: state and turn
  hcs wait <sid> <all|any|n> [--timeout S]     worker lines end with result=ok|missing
  hcs result <sid> <n> [--head N|--full]
  hcs review <sid> <n>                         scope + acceptance command + result file
  hcs merge <sid> <n> --repo <path> --branch <name>    needs a passing review
  hcs send <sid> <n> "<text>"
  hcs close <sid>                              ends the root and its workers
  hcs sessions                                 live sessions; leftovers are never reclaimed

spawn reads the task book on stdin (agent defaults to pig):
  ## goal     fix the 500 in the login endpoint
  ## accept   pytest tests/test_login.py -q
  ## scope    src/auth/login.py        (paths, or read-only)
"""


def die(msg, code=1):
    print(f"error: {msg}")
    sys.exit(code)


def hc(*args, timeout=120):
    """Run hc. Options must come before the program arguments (hc parses in order)."""
    try:
        return subprocess.run(["hc", *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        die(f"hc {' '.join(args)} timed out")


def hc_json(*args, **kw):
    p = hc(*args, **kw)
    if p.returncode != 0:
        die(f"hc {' '.join(args)}: {(p.stderr or p.stdout).strip()}")
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        die(f"hc {' '.join(args)}: unparsable output: {p.stdout[:200]!r}")


def hc_exec(cwd, argv, timeout=600):
    """Run a program in a worker's environment. Returns (code, output). Output is not stripped."""
    p = hc("exec", "--cwd", cwd, "--timeout", str(timeout), *argv, timeout=timeout + 60)
    return p.returncode, p.stdout + p.stderr


def sdir(sid):
    return os.path.join(BASE, sid)


def load_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        die(f"missing {path}; run `hcs open {os.path.basename(os.path.dirname(path))}` first")
    except json.JSONDecodeError:
        die(f"corrupt {path}")


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def session(sid):
    return load_json(os.path.join(sdir(sid), "session.json"))


def task(sid, n):
    return load_json(os.path.join(sdir(sid), "tasks", f"{n}.json"))


def save_task(sid, data):
    save_json(os.path.join(sdir(sid), "tasks", f"{data['n']}.json"), data)


def read_screen(addr):
    p = hc("read", addr)
    return p.stdout if p.returncode == 0 else ""


def status_of(addr):
    t = hc_json("get", "--json", addr)
    return t, (t.get("status") or {}).get("state")


def select_yes(addr, expect):
    """Move a gate's cursor to `expect`, verify on screen, then confirm. One key per call."""
    hc("keys", addr, "down")
    time.sleep(0.6)
    if f"❯ {expect}" not in read_screen(addr):
        return False
    hc("keys", addr, "enter")
    time.sleep(1.0)
    return True


def wait_ready(addr, timeout):
    """Wait until the agent is idle with no startup gate on screen."""
    deadline = time.time() + timeout
    last_key, still = None, 0
    while time.time() < deadline:
        t, st = status_of(addr)
        if t.get("state") == "finished":
            tail = " ".join(read_screen(addr).split())[-160:]
            return False, f"exited code={t.get('exit_code')}: {tail}"
        if st == "idle":
            return True, ""
        screen = read_screen(addr)
        if "trust this folder" in screen:
            if not select_yes(addr, "Yes, I trust this folder"):
                return False, "gate trust: keys not confirmed"
            continue
        if "Bypass Permissions mode" in screen and "Yes, I accept" in screen:
            if not select_yes(addr, "Yes, I accept"):
                return False, "gate bypass: keys not confirmed"
            continue
        if "Trust this folder?" in screen and "Trust and continue" in screen:
            if "› 1. Trust and continue" not in screen:
                return False, "gate codex trust: unexpected cursor"
            hc("keys", addr, "enter")
            time.sleep(1.0)
            continue
        if "Update available" in screen:
            hc("keys", addr, "esc")
            time.sleep(1.0)
            continue
        if st == "blocked":
            return False, "blocked: " + str((t.get("status") or {}).get("msg", "?"))
        if st is None:
            key = screen[-400:]
            if key == last_key:
                still += 1
                if still > 20:
                    return False, "unknown screen: " + " ".join(screen.split())[:160]
            else:
                last_key, still = key, 0
        time.sleep(1.0)
    return False, "timeout waiting for readiness"


# --- task book -------------------------------------------------------------

KEYS = {
    "目标": "goal", "goal": "goal",
    "验收标准": "accept", "accept": "accept", "acceptance": "accept",
    "文件域": "scope", "scope": "scope", "files": "scope",
}


KEY_RE = re.compile(
    r"^##\s*(目标|验收标准|文件域|goal|accept|acceptance|scope|files)(?:\s*[:：]\s*|\s+|$)(.*)$",
    re.I,
)


def parse_task(text):
    fields, cur = {}, None
    for line in text.splitlines():
        m = KEY_RE.match(line)
        if m:
            cur = KEYS[m.group(1).strip().lower()]
            fields.setdefault(cur, [])
            if m.group(2).strip():
                fields[cur].append(m.group(2).strip())
            continue
        if line.startswith("##"):
            cur = None  # an unknown heading ends the section
            continue
        if cur:
            fields[cur].append(line)
    return {k: "\n".join(v).strip() for k, v in fields.items()}


def build_book(n, fields, read_only, result, root):
    scope = "本任务只读：不要修改任何文件。" if read_only else (
        f"只允许修改这些路径：{fields['scope']}")
    return "\n".join([
        f"[任务书 #{n}]",
        "",
        "目标：",
        fields["goal"],
        "",
        "验收标准：",
        fields["accept"],
        "",
        "范围：",
        scope,
        "",
        "禁止项：",
        "- 不派发子任务（不要调用 hc run，不要启动其他 agent）",
        "- 不执行 git push，不修改范围之外的任何文件，不安装全局依赖",
        "",
        "结果：",
        f"- 把结论写入文件 {result}：第一段是不超过 10 行的摘要（做了什么、结论、遗留问题），后面再写细节",
        f"- 完成或卡住时执行这条命令：hc send {root} '{n} <一句话摘要>'",
    ])


# --- commands --------------------------------------------------------------

def cmd_open(name, space):
    sid = f"{name}-{secrets.token_hex(2)}"
    d = sdir(sid)
    os.makedirs(os.path.join(d, "tasks"), exist_ok=True)
    space = space or "sp" + secrets.token_hex(16)
    labels = [f"hcsub={sid}", "role=root"]
    if not NO_GUI:
        labels.append(f"herdr.space={space}")
    args = ["run", "--bg", "--json", "--name", f"hc-{sid}-root", "--cwd", d, "--no-notify"]
    for label in labels:
        args += ["--label", label]
    args += ["sh", "-c", f"cat >> {d}/events.log"]
    addr = hc_json(*args)["address"]
    save_json(os.path.join(d, "session.json"), {
        "sid": sid, "root": addr, "space": space, "gui": not NO_GUI,
        "created": int(time.time()),
    })
    print(f"session {sid} root {addr} space {space}{' (gui off)' if NO_GUI else ''} dir {d}")


def cmd_spawn(sid, n, agent, cwd, read_only, timeout, sandbox, model=None, effort=None):
    if agent not in AGENTS:
        die(f"unknown agent {agent}; one of {', '.join(AGENTS)}")
    meta = session(sid)
    fields = parse_task(sys.stdin.read())
    missing = [k for k in ("goal", "accept", "scope") if not fields.get(k)]
    if missing:
        die("task book missing sections: " + ", ".join(missing) + " (use `## 目标` / `## 验收标准` / `## 文件域`)")
    read_only = read_only or fields["scope"].strip().lower() == "read-only"
    if not read_only:
        code, _ = hc_exec(cwd, ["git", "rev-parse", "--is-inside-work-tree"], timeout=60)
        if code != 0:
            die(f"a write task needs a git repository (review reads git status): {cwd}; "
                "use --read-only or a git worktree")
    result = os.path.join(sdir(sid), f"{n}-{agent}.md")
    open(result, "a").close()  # pre-create, so a worker that never writes is visible
    book = build_book(n, fields, read_only, result, meta["root"])
    if len(book) > 800:
        print(f"warn: task book is {len(book)} chars; keep it to goal / acceptance / scope / pointers")
    with open(os.path.join(sdir(sid), "tasks", f"{n}.book.md"), "w") as f:
        f.write(book)

    argv = list(AGENTS[agent])
    if agent in ("pig", "pi"):
        slug = re.sub(r"[^a-z0-9]+", "-", fields["goal"].lower()).strip("-")[:24] or "task"
        argv += ["--name", f"{n} {slug}"]
    if model:
        argv += ["--model", model]
    if effort:
        if agent == "codex":
            argv += ["-c", f'model_reasoning_effort="{effort}"']
        else:
            argv += [EFFORT_FLAG[agent], effort]
    if sandbox:
        argv = ["sandbox-exec", "-p", SANDBOX_PROFILE.format(cwd=os.path.realpath(cwd),
                                                            home=os.path.expanduser("~"))] + argv
    name = f"hc-{sid}-{n}-{agent}"
    args = ["run", "--bg", "--json", "--name", name, "--cwd", cwd, "--parent", meta["root"]]
    for label in [f"hcsub={sid}", "role=worker", f"task={n}"] + (
            [] if NO_GUI else [f"herdr.space={meta['space']}"]):
        args += ["--label", label]
    addr = hc_json(*args, *argv)["address"]

    ok, why = wait_ready(addr, timeout)
    data = {
        "n": n, "agent": agent, "name": name, "addr": addr, "cwd": cwd,
        "read_only": read_only, "scope": fields["scope"], "accept": fields["accept"],
        "goal": fields["goal"], "result": result, "sandbox": sandbox,
    }
    save_task(sid, data)
    if not ok:
        print(f"{n} {agent} {addr} not-ready {why}")
        sys.exit(2)
    started = hc_json("send", "--json", addr, book).get("started")
    extra = (f" model={model}" if model else "") + (f" effort={effort}" if effort else "")
    print(f"{n} {agent} {addr} started={started} cwd={cwd}{extra} result={result}")
    if not started:
        sys.exit(2)


def tasks_by_addr(sid):
    out = {}
    tdir = os.path.join(sdir(sid), "tasks")
    for fn in sorted(os.listdir(tdir)) if os.path.isdir(tdir) else []:
        if fn.endswith(".json"):
            with open(os.path.join(tdir, fn)) as f:
                d = json.load(f)
            out[d["addr"]] = d
    return out


def cmd_ls(sid):
    meta = session(sid)
    terms = hc_json("ls", "--json", "--all", "--label", f"hcsub={sid}")["terminals"]
    known = tasks_by_addr(sid)
    for t in sorted(terms, key=lambda x: x["address"]):
        st = t.get("status") or t.get("state")
        if t["address"] == meta["root"]:
            print(f"root {t['address']} {st}")
        else:
            d = known.get(t["address"])
            print(f"{d['n'] if d else '?'} {d['agent'] if d else '?'} {t['address']} {st} turn={t.get('turn')}")


def result_state(d):
    path = d.get("result")
    return "ok" if path and os.path.exists(path) and os.path.getsize(path) > 0 else "missing"


def cmd_wait(sid, mode, timeout):
    meta = session(sid)
    known = tasks_by_addr(sid)
    if mode in ("any", "all"):
        p = hc_json("wait", "--json", "--children", mode, meta["root"], "--timeout", str(timeout),
                    timeout=timeout + 60)
        for c in p.get("children", []):
            d = known.get(c["terminal"])
            extra = f" result={result_state(d)}" if d else ""
            print(f"{d['n'] if d else '?'} {d['agent'] if d else '?'} {c['terminal']} "
                  f"{c.get('status') or c.get('reason')} turn={c.get('turn')}{extra}")
        print(f"wait {p['reason']}")
    else:
        d = task(sid, mode)
        p = hc_json("wait", "--json", d["addr"], "--timeout", str(timeout), timeout=timeout + 60)
        print(f"{d['n']} {d['agent']} {d['addr']} {p.get('status') or p.get('reason')} "
              f"turn={p.get('turn')} result={result_state(d)}")


def cmd_result(sid, n, head, full):
    d = task(sid, n)
    args = ["file", "read", d["result"]]
    if not full:
        args += ["--limit", str(head)]
    p = hc(*args)
    if p.returncode != 0 or not p.stdout.strip():
        print(f"{n} result missing: {d['result']}")
        print(f'  fix: hcs send {sid} {n} "把结果写入 {d["result"]}，第一段先写不超过 10 行的摘要"')
        sys.exit(2)
    sys.stdout.write(p.stdout)
    if not full and p.stdout.count("\n") >= head:
        print(f"... (first {head} lines; --full for the whole file)")


def cmd_send(sid, n, text):
    d = task(sid, n)
    print(f"{n} send started={hc_json('send', '--json', d['addr'], text).get('started')}")


def changed_paths(cwd):
    code, out = hc_exec(cwd, ["git", "status", "--porcelain"])
    if code != 0:
        return None, out
    paths = []
    for line in out.splitlines():
        if not line.strip():
            continue
        m = re.match(r"^.{2} (.*)$", line)
        entry = m.group(1) if m else line[3:]
        for part in entry.split(" -> "):
            paths.append(part.strip().strip('"'))
    return paths, out


def in_scope(path, scope):
    for s in [x.strip() for x in re.split(r"[,\n]", scope) if x.strip()]:
        s = s.rstrip("/")
        if path == s or path.startswith(s + "/"):
            return True
    return False


def review(sid, n):
    d = task(sid, n)
    problems, out_of_scope = [], []
    if not os.path.exists(d["result"]) or os.path.getsize(d["result"]) == 0:
        problems.append(f"result file missing or empty: {d['result']}")
    if not d["read_only"]:
        paths, raw = changed_paths(d["cwd"])
        if paths is None:
            problems.append("git status failed: " + raw.strip()[:200])
        else:
            out_of_scope = [p for p in paths if not in_scope(p, d["scope"])]
            if out_of_scope:
                problems.append(f"{len(out_of_scope)} path(s) outside scope")
        if d["accept"].strip():
            code, out = hc_exec(d["cwd"], ["sh", "-c", d["accept"]])
            if code != 0:
                problems.append(f"accept command exited {code}: {out.strip()[-200:]}")
    return d, problems, out_of_scope


def cmd_review(sid, n):
    d, problems, oos = review(sid, n)
    print(f"{n} review {'pass' if not problems else 'fail'}")
    for p in problems:
        print(f"  problem: {p}")
    for p in oos:
        print(f"  out-of-scope: {p}")
    if problems:
        sys.exit(2)


def cmd_merge(sid, n, repo, branch):
    d, problems, oos = review(sid, n)
    if problems:
        print(f"{n} merge refused: review failed")
        for p in problems:
            print(f"  problem: {p}")
        for p in oos:
            print(f"  out-of-scope: {p}")
        sys.exit(2)
    code, out = hc_exec(repo, ["git", "merge", "--no-ff", branch])
    print(f"{n} merge {'ok' if code == 0 else 'failed'} branch={branch}")
    if out.strip():
        print("  " + out.strip().replace("\n", "\n  "))
    if code != 0:
        sys.exit(2)


def terminals_of(sid):
    return hc_json("ls", "--json", "--all", "--label", f"hcsub={sid}")["terminals"]


def close_session(sid):
    meta = session(sid)
    terms = terminals_of(sid)
    hc("kill", meta["root"])
    for t in terms:
        if t.get("state") == "live":
            hc("kill", t["address"])
    for t in terms:
        hc("rm", t["address"])
    return len(terms)


def cmd_close(sid):
    n = close_session(sid)
    print(f"closed {sid} terminals={n} dir={sdir(sid)} (worktrees untouched)")


def cmd_sessions():
    for t in hc_json("ls", "--json", "--label", "role=root")["terminals"]:
        labels = hc_json("get", "--json", t["address"]).get("labels") or {}
        print(f"{labels.get('hcsub', '?')} root {t['address']}")


BOOL_OPTS = ("read-only", "sandbox", "full")
VALUE_OPTS = ("timeout", "head", "model", "effort", "agent", "space", "repo", "branch")


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(HELP)
        return 0
    cmd, rest = argv[1], argv[2:]
    opts = {}
    pos = []
    i = 0
    while i < len(rest):
        a = rest[i]
        if a.startswith("--"):
            key = a[2:]
            if key in BOOL_OPTS:
                opts[key] = True
            elif key in VALUE_OPTS:
                if i + 1 >= len(rest):
                    die(f"--{key} needs a value")
                opts[key] = rest[i + 1]
                i += 1
            else:
                die(f"unknown option --{key}")
        else:
            pos.append(a)
        i += 1
    timeout = int(opts.get("timeout", DEFAULT_TIMEOUT))

    if cmd == "open" and len(pos) == 1:
        cmd_open(pos[0], opts.get("space"))
    elif cmd == "spawn" and len(pos) == 3:
        if not os.path.isdir(pos[2]):
            die(f"cwd is not a directory: {pos[2]}")
        cmd_spawn(pos[0], pos[1], opts.get("agent", "pig"), pos[2], opts.get("read-only", False),
                  timeout, opts.get("sandbox", False), opts.get("model"), opts.get("effort"))
    elif cmd == "spawn":
        die("usage: hcs spawn <sid> <n> <cwd> [--agent <a>] [flags]   (task book on stdin)")
    elif cmd == "ls" and len(pos) == 1:
        cmd_ls(pos[0])
    elif cmd == "wait" and len(pos) == 2:
        cmd_wait(pos[0], pos[1], timeout)
    elif cmd == "result" and len(pos) == 2:
        cmd_result(pos[0], pos[1], int(opts.get("head", 40)), opts.get("full", False))
    elif cmd == "review" and len(pos) == 2:
        cmd_review(pos[0], pos[1])
    elif cmd == "merge" and len(pos) == 2 and "repo" in opts and "branch" in opts:
        cmd_merge(pos[0], pos[1], opts["repo"], opts["branch"])
    elif cmd == "send" and len(pos) == 3:
        cmd_send(pos[0], pos[1], pos[2])
    elif cmd == "close" and len(pos) == 1:
        cmd_close(pos[0])
    elif cmd == "sessions" and not pos:
        cmd_sessions()
    else:
        die(f"bad usage: hcs {' '.join(argv[1:])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
