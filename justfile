# herdr-fleet quick launch recipes
# Usage: just <recipe>
# Requires: herdr (brew install herdr), pi coding agent

HERDR_FLEET := herdr-fleet
AGENT       := pi

# Show active workspaces and agents
status:
    {{HERDR_FLEET}} status

# Close all workspaces
clean:
    {{HERDR_FLEET}} clean

# Boot a 4-pane grid
grid n=4:
    {{HERDR_FLEET}} grid -n {{n}}

# Fleet: N agents, same prompt, collect all results
fleet prompt n=3:
    {{HERDR_FLEET}} fleet -n {{n}} -a {{AGENT}} "{{prompt}}"

# Race: N agents compete, first answer wins
race prompt n=4:
    {{HERDR_FLEET}} race -n {{n}} -a {{AGENT}} "{{prompt}}"

# Three-tier team: 1 lead + 3 workers
team prompt="" w=4:
    {{HERDR_FLEET}} team -w {{w}} --prompt "{{prompt}}"

# Broadcast a prompt to all panes in active workspace
send prompt:
    {{HERDR_FLEET}} send "{{prompt}}"

# Read output from all panes
read:
    {{HERDR_FLEET}} read

# Security review fleet — 3 agents scan a repo for vulns
secfleet repo:
    {{HERDR_FLEET}} fleet -n 3 -a {{AGENT}} -C {{repo}} "List the top 3 security vulnerabilities in this repository."

# Bugfix race — 4 agents race to find a bug
bugrace repo bugdesc:
    {{HERDR_FLEET}} race -n 4 -a {{AGENT}} -C {{repo}} "{{bugdesc}}"
