#!/usr/bin/env python3
"""Multi-agent fleet orchestration on top of herdr.

Patterns:
  fleet <prompt>   — N agents in a grid, same prompt, collect all results
  race  <prompt>   — N agents in a grid, same prompt, first finisher wins
  team  [prompt]   — three-tier layout (lead + workers)
  grid  [-n N]     — boot empty grid of panes
  send  <prompt>   — broadcast a prompt to all panes
  read  [pane]     — collect output from all panes (or one)
  clean            — close all workspaces
  status           — show active workspaces + agents
"""
import subprocess, json, sys, time, argparse, textwrap, os, shutil

HERDR = os.environ.get("HERDR_BIN", "herdr")


def run(*args, quiet=False):
    r = subprocess.run([HERDR] + list(args), capture_output=True, text=True, timeout=30)
    if r.returncode != 0 and not quiet:
        print(f"  ! herdr {' '.join(args[:3])} -> {r.stderr.strip()[:120]}", file=sys.stderr)
    return r


def jrun(*args):
    r = run(*args)
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {}


# ── herdr wrappers ──────────────────────────────────────────────

def create_workspace(label, cwd):
    d = jrun("workspace", "create", "--label", label, "--cwd", cwd)
    ws = d.get("result", {}).get("workspace", {})
    root = d.get("result", {}).get("root_pane", {})
    return ws.get("workspace_id"), root.get("pane_id")


def list_workspaces():
    return jrun("workspace", "list").get("result", {}).get("workspaces", [])


def list_panes(ws_id):
    return jrun("pane", "list", "--workspace", ws_id).get("result", {}).get("panes", [])


def list_agents():
    return jrun("agent", "list").get("result", {}).get("agents", [])


def split_pane(pane_id, direction, ratio=0.5, cwd=None):
    cmd = ["pane", "split", pane_id, "--direction", direction, "--ratio", str(ratio)]
    if cwd:
        cmd += ["--cwd", cwd]
    return jrun(*cmd).get("result", {}).get("pane", {}).get("pane_id")


def read_pane(pane_id, lines=80):
    r = run("pane", "read", pane_id, "--source", "recent", "--lines", str(lines), "--format", "text")
    return r.stdout.strip()


def run_cmd(pane_id, cmd):
    run("pane", "run", pane_id, cmd)


def close_workspace(ws_id):
    run("workspace", "close", ws_id)


def notify(title, body=""):
    cmd = ["notification", "show", title]
    if body:
        cmd += ["--body", body]
    run(*cmd)


def start_agent(name, agent_bin, prompt, cwd, ws_id=None, split=None):
    cmd = ["agent", "start", name, "--cwd", cwd]
    if ws_id:
        cmd += ["--workspace", ws_id]
    if split:
        cmd += ["--split", split]
    cmd += ["--", agent_bin, prompt]
    d = jrun(*cmd)
    return d.get("result", {}).get("type") == "agent_started"


def wait_agent(name, status="idle", timeout_ms=300000):
    run("agent", "wait", name, "--status", status, "--timeout", str(timeout_ms), quiet=True)


# ── agent path resolution ───────────────────────────────────────

def resolve_agent(name):
    """Return absolute path to agent binary, or None."""
    candidates = {
        "pi": ["pi", "/run/current-system/sw/bin/pi"],
        "opencode": ["opencode", "/run/current-system/sw/bin/opencode"],
    }
    for path in candidates.get(name, [name]):
        if os.path.isabs(path) and os.path.isfile(path):
            return path
        found = shutil.which(path)
        if found:
            return found
    return None


# ── grid builder ────────────────────────────────────────────────

def _grid_dims(n):
    cols = max(1, int(n ** 0.5 + 0.999))
    rows = (n + cols - 1) // cols
    return cols, rows


def build_grid(ws_id, root_pane, n, cwd):
    if n <= 1:
        return [root_pane]
    cols, rows = _grid_dims(n)
    panes = [root_pane]
    for _ in range(cols - 1):
        np = split_pane(root_pane, "right", 1.0 / cols, cwd)
        if np:
            panes.append(np)
    row_panes = list(panes)
    for _ in range(1, rows):
        for src in row_panes:
            if len(panes) >= n:
                break
            np = split_pane(src, "down", 1.0 / rows, cwd)
            if np:
                panes.append(np)
        if len(panes) >= n:
            break
    return panes[:n]


# ── subcommands ─────────────────────────────────────────────────

def cmd_grid(args):
    cwd = args.cwd or os.getcwd()
    ws, root = create_workspace(args.label, cwd)
    if not ws:
        print("failed to create workspace", file=sys.stderr)
        return 1
    panes = build_grid(ws, root, args.count, cwd)
    c, r = _grid_dims(args.count)
    print(f"✦ workspace {ws} '{args.label}'  {args.count} panes ({c}x{r})  cwd={cwd}")
    for p in panes:
        print(f"  {p}")
    return 0


def cmd_fleet(args):
    """Boot N agents, send same prompt, wait for all, collect."""
    cwd = args.cwd or os.getcwd()
    agent_bin = resolve_agent(args.agent)
    if not agent_bin:
        print(f"agent '{args.agent}' not found in PATH", file=sys.stderr)
        return 1

    ws, root = create_workspace(args.label, cwd)
    panes = build_grid(ws, root, args.count, cwd)
    c, r = _grid_dims(args.count)
    print(f"✦ fleet: {args.count}x {args.agent} ({c}x{r}) in '{args.label}'")
    print(f"  prompt: \"{args.prompt[:70]}{'...' if len(args.prompt) > 70 else ''}\"")

    names = []
    for i, pane in enumerate(panes):
        name = f"{args.agent}-{i+1}"
        ok = start_agent(name, agent_bin, args.prompt, cwd, ws_id=ws)
        names.append(name)
        tag = "✓" if ok else "✗"
        print(f"  {tag} {name} -> {pane}")

    print(f"\n⏳ waiting for {len(names)} agents to finish (timeout {args.timeout}s)...")
    deadline = time.time() + args.timeout
    finished = set()
    while len(finished) < len(names) and time.time() < deadline:
        for name in names:
            if name in finished:
                continue
            agents = {a.get("name"): a.get("agent_status") for a in list_agents()}
            if agents.get(name) == "idle":
                # double-check it's not just starting up
                time.sleep(1)
                agents = {a.get("name"): a.get("agent_status") for a in list_agents()}
                if agents.get(name) == "idle":
                    finished.add(name)
                    print(f"  ✓ {name} done ({len(finished)}/{len(names)})")
        if len(finished) < len(names):
            time.sleep(3)

    notify("Fleet complete", f"{len(finished)}/{len(names)} agents finished")
    print(f"\n{'='*60}")
    print(f"RESULTS: {len(finished)}/{len(names)} finished")
    print(f"{'='*60}")
    for name in names:
        print(f"\n━━━ {name} {'─' * (50 - len(name))}")
        out = run("agent", "read", name, "--lines", str(args.lines), "--format", "text", quiet=True)
        try:
            text = json.loads(out.stdout).get("result", {}).get("read", {}).get("text", out.stdout)
        except json.JSONDecodeError:
            text = out.stdout
        print(text)
    return 0


def cmd_race(args):
    """Boot N agents, first to finish wins."""
    cwd = args.cwd or os.getcwd()
    agent_bin = resolve_agent(args.agent)
    if not agent_bin:
        print(f"agent '{args.agent}' not found", file=sys.stderr)
        return 1

    ws, root = create_workspace("race-" + str(int(time.time())), cwd)
    panes = build_grid(ws, root, args.count, cwd)
    print(f"🏁 race: {args.count}x {args.agent}")
    print(f"  prompt: \"{args.prompt[:70]}{'...' if len(args.prompt) > 70 else ''}\"")

    names = []
    for i, pane in enumerate(panes):
        name = f"racer-{i+1}"
        start_agent(name, agent_bin, args.prompt, cwd, ws_id=ws)
        names.append(name)
    print(f"  launched {len(names)} agents, polling for winner...")

    deadline = time.time() + args.timeout
    while time.time() < deadline:
        for name in names:
            agents = {a.get("name"): a.get("agent_status") for a in list_agents()}
            if agents.get(name) == "idle":
                time.sleep(1)
                agents = {a.get("name"): a.get("agent_status") for a in list_agents()}
                if agents.get(name) == "idle":
                    print(f"\n★ WINNER: {name}")
                    out = run("agent", "read", name, "--lines", "40", "--format", "text", quiet=True)
                    try:
                        text = json.loads(out.stdout).get("result", {}).get("read", {}).get("text", "")
                    except json.JSONDecodeError:
                        text = out.stdout
                    print(text)
                    notify("Race won", f"Winner: {name}")
                    return 0
        time.sleep(2)
    print("⏰ timeout — no winner", file=sys.stderr)
    return 1


def cmd_team(args):
    """Three-tier: lead on left, workers stacked on right."""
    cwd = args.cwd or os.getcwd()
    ws, root = create_workspace(args.label, cwd)
    n = args.workers
    workers_root = split_pane(root, "right", 0.55, cwd)
    panes = [root]
    cur = workers_root
    for i in range(n - 2):
        nxt = split_pane(cur, "down", 1.0 / (n - 1 - i), cwd)
        if cur:
            panes.append(cur)
        cur = nxt
    if cur:
        panes.append(cur)
    panes = panes[:n]

    roles = ["LEAD"] + [f"WORKER-{i}" for i in range(1, n)]
    print(f"✦ team {ws} '{args.label}'  1 lead + {n-1} workers  cwd={cwd}")
    for pane, role in zip(panes, roles):
        run_cmd(pane, f"echo '◆ {role}  [{pane}]'")
        print(f"  {role:12s} {pane}")

    if args.prompt:
        agent_bin = resolve_agent(args.agent)
        if agent_bin:
            print(f"\n  launching {args.agent} agents...")
            for i, (pane, role) in enumerate(zip(panes, roles)):
                name = f"{args.label}-{role.lower()}"
                start_agent(name, agent_bin, args.prompt, cwd, ws_id=ws)
                print(f"  ✓ {name}")
    return 0


def cmd_send(args):
    workspaces = list_workspaces()
    if not workspaces:
        print("no workspaces", file=sys.stderr)
        return 1
    ws_id = workspaces[0]["workspace_id"]
    panes = list_panes(ws_id)
    prompt = args.prompt
    if prompt == "-":
        prompt = sys.stdin.read().strip()
    print(f"→ broadcasting to {len(panes)} panes:")
    for p in panes:
        run_cmd(p["pane_id"], prompt)
        print(f"  ✓ {p['pane_id']}")
    return 0


def cmd_read(args):
    if args.pane:
        print(read_pane(args.pane, args.lines))
        return 0
    workspaces = list_workspaces()
    if not workspaces:
        print("no workspaces", file=sys.stderr)
        return 1
    for ws in workspaces:
        panes = list_panes(ws["workspace_id"])
        for p in panes:
            print(f"\n━━━ {p['pane_id']} {'─' * (50 - len(p['pane_id']))}")
            print(read_pane(p["pane_id"], args.lines))
    return 0


def cmd_clean(args):
    workspaces = list_workspaces()
    for ws in workspaces:
        close_workspace(ws["workspace_id"])
        print(f"  ✗ closed {ws['workspace_id']} '{ws['label']}'")
    print(f"closed {len(workspaces)} workspaces")
    return 0


def cmd_status(args):
    workspaces = list_workspaces()
    agents = list_agents()
    if not workspaces and not agents:
        print("no active workspaces or agents")
        return 0
    for ws in workspaces:
        panes = list_panes(ws["workspace_id"])
        print(f"  {ws['workspace_id']}  '{ws['label']}'  {len(panes)} panes")
    if agents:
        print(f"agents:")
        for a in agents:
            print(f"  {a.get('name','?'):20s} pane={a.get('pane_id','?')}  status={a.get('agent_status','?')}")
    return 0


def main():
    p = argparse.ArgumentParser(
        description="herdr fleet orchestration — multi-agent patterns",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""
          examples:
            herdr-fleet fleet -n 3 "review this code for bugs"
            herdr-fleet race  -n 4 "find the bug in main.py"
            herdr-fleet team  -w 4 --prompt "add tests for utils.py"
            herdr-fleet grid  -n 4
            herdr-fleet send  "echo done"
        """))
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("grid", help="boot empty pane grid")
    g.add_argument("-n", "--count", type=int, default=4)
    g.add_argument("-l", "--label", default="grid")
    g.add_argument("-C", "--cwd")
    g.set_defaults(func=cmd_grid)

    f = sub.add_parser("fleet", help="N agents, same prompt, collect all")
    f.add_argument("prompt", help="prompt (quote it)")
    f.add_argument("-n", "--count", type=int, default=3)
    f.add_argument("-a", "--agent", default="pi", help="agent binary (pi/opencode)")
    f.add_argument("-l", "--label", default="fleet")
    f.add_argument("-C", "--cwd")
    f.add_argument("-L", "--lines", type=int, default=60, help="output lines per agent")
    f.add_argument("-t", "--timeout", type=int, default=300, help="timeout seconds")
    f.set_defaults(func=cmd_fleet)

    rc = sub.add_parser("race", help="N agents, first finisher wins")
    rc.add_argument("prompt")
    rc.add_argument("-n", "--count", type=int, default=4)
    rc.add_argument("-a", "--agent", default="pi")
    rc.add_argument("-C", "--cwd")
    rc.add_argument("-t", "--timeout", type=int, default=300)
    rc.set_defaults(func=cmd_race)

    t = sub.add_parser("team", help="three-tier layout: lead + workers")
    t.add_argument("prompt", nargs="?", default=None)
    t.add_argument("-w", "--workers", type=int, default=4, help="total panes incl. lead")
    t.add_argument("-a", "--agent", default="pi")
    t.add_argument("-l", "--label", default="team")
    t.add_argument("-C", "--cwd")
    t.set_defaults(func=cmd_team)

    s = sub.add_parser("send", help="broadcast a prompt to all panes")
    s.add_argument("prompt", help="prompt (or - for stdin)")
    s.set_defaults(func=cmd_send)

    rd = sub.add_parser("read", help="collect output from panes")
    rd.add_argument("pane", nargs="?", default=None, help="specific pane id")
    rd.add_argument("-L", "--lines", type=int, default=80)
    rd.set_defaults(func=cmd_read)

    sub.add_parser("clean", help="close all workspaces").set_defaults(func=cmd_clean)
    sub.add_parser("status", help="show workspaces + agents").set_defaults(func=cmd_status)

    args = p.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
