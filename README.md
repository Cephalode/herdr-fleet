# herdr-fleet

Multi-agent fleet orchestration on top of [herdr](https://herdr.dev) — a terminal workspace manager with a programmatic socket API.

Implements the multi-agent patterns from the [CMUX orchestration video](https://www.youtube.com/watch?v=WAFUMBLOjHo), using herdr instead.

## Setup

```bash
brew install herdr
brew services start herdr
herdr integration install pi        # makes pi report agent status back
herdr integration install opencode  # optional

pip install herdr-fleet             # or: pip install git+https://github.com/Cephalode/herdr-fleet
```

## Commands

```
fleet <prompt> -n 3   3 agents, same prompt, collect all results
race  <prompt> -n 4   4 agents compete, first answer wins
team  <prompt> -w 4   three-tier: lead + 3 workers
grid  -n 4            boot empty 2x2 pane grid
send  <prompt>        broadcast to all panes
read                  collect output from all panes
clean                 close all workspaces
status                show workspaces + agents
```

## Usage

```bash
# 3 agents review code in parallel
herdr-fleet fleet -n 3 "review this code for security issues"

# 4 agents race to find a bug
herdr-fleet race -n 4 "find the off-by-one in parser.py"

# justfile shortcuts
just fleet "add tests for utils.py" 3
just race "fix the memory leak" 4
just secfleet ~/devel/myproject
```

## How it works

herdr gives programmatic access to terminal panes via a Unix socket:
- `herdr workspace create` — make a workspace
- `herdr pane split` — split into a grid
- `herdr agent start` — launch a coding agent in a pane
- `herdr agent wait --status idle` — block until agent finishes
- `herdr agent read` — capture agent output
- `herdr notification show` — desktop notification

The pi/opencode integrations report agent state (idle/working/blocked) back to herdr, enabling the wait/poll loop that makes fleet and race patterns work.

## License

MIT
