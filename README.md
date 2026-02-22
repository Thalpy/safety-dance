# Claude Sandbox 🐱📦

Run Claude Code in a sandboxed Docker container with full permissions. Safe danger.

Claude Code has powerful tools (bash, file editing, etc.) that normally require permission prompts. This project lets you:

1. **Run Claude with `--dangerously-skip-permissions`** (full autonomy)
2. **Inside a Docker container** (can't damage your host system)
3. **Control it programmatically** (via Python or CLI)
4. **Watch it work** (attach to see the TUI in real-time)

## Quick Start

```bash
# Build the sandbox image
docker build -t claude-sandbox .

# Copy your Claude auth (one-time setup)
# You must have already run `claude` and signed in on your host machine
docker run --rm -v ~/.claude:/root/.claude:ro claude-sandbox echo "Auth OK"

# Run a query
./sandbox-cli.py query "explain this codebase" --workdir ./my-project

# Or start interactive control
./sandbox-cli.py start --workdir ./my-project
./sandbox-cli.py send "refactor the auth module"
./sandbox-cli.py read
./sandbox-cli.py attach  # Watch Claude work in real-time
./sandbox-cli.py stop
```

## Installation

### Prerequisites

- Docker
- Python 3.10+
- Claude Code CLI installed and authenticated on host (`claude` command works)

### Setup

```bash
# Clone the repo
git clone https://github.com/yourname/claude-sandbox.git
cd claude-sandbox

# Build the Docker image
docker build -t claude-sandbox .

# Install Python package (optional, for library usage)
pip install -e .
```

## Usage

### CLI

```bash
# One-shot query (start container, run query, stop)
./sandbox-cli.py query "write tests for the API" --workdir ./project

# Long-running session
./sandbox-cli.py start --workdir ./project
./sandbox-cli.py send "first, explain the codebase structure"
./sandbox-cli.py read  # See Claude's response
./sandbox-cli.py send "now refactor the database module"
./sandbox-cli.py attach  # Attach to watch in real-time (Ctrl+B, D to detach)
./sandbox-cli.py stop
```

### Python Library

```python
from claude_sandbox import ClaudeSandbox

# One-shot query
with ClaudeSandbox(workdir="./my-project") as sandbox:
    response = sandbox.query("explain this codebase")
    print(response)

# Long-running session
sandbox = ClaudeSandbox(workdir="./my-project")
sandbox.start()

sandbox.send("refactor the auth module")
# Wait for Claude to work...
output = sandbox.read()
print(output)

sandbox.send("now write tests")
# ...

sandbox.stop()
```

### Streaming Responses

```python
from claude_sandbox import ClaudeSandbox

sandbox = ClaudeSandbox(workdir="./project")
sandbox.start()

sandbox.send("write a comprehensive README")

# Poll for output
import time
last_output = ""
while True:
    output = sandbox.read()
    if output != last_output:
        new_content = output[len(last_output):]
        print(new_content, end="", flush=True)
        last_output = output
    
    if sandbox.is_idle():
        break
    time.sleep(0.5)

sandbox.stop()
```

## Configuration

### Resource Limits

```python
sandbox = ClaudeSandbox(
    workdir="./project",
    memory_limit="4g",      # Max memory
    cpu_limit=2.0,          # Max CPUs
    timeout=600,            # Query timeout (seconds)
)
```

### Network Isolation

```python
# Full network access (default)
sandbox = ClaudeSandbox(workdir="./project", network="bridge")

# No network (maximum isolation, but Claude can't reach Anthropic API)
# Only useful if you're using a local model
sandbox = ClaudeSandbox(workdir="./project", network="none")
```

### Read-Only Mode

```python
# Claude can see but not modify your project
sandbox = ClaudeSandbox(workdir="./project", readonly=True)
```

## How It Works

```
┌─────────────────────────────────────────────────┐
│                   Host Machine                   │
│                                                  │
│  ┌─────────────┐      ┌─────────────────────┐   │
│  │ Python CLI  │──────│   Docker Container  │   │
│  │ or Library  │ tmux │  ┌───────────────┐  │   │
│  └─────────────┘ cmds │  │  Claude Code  │  │   │
│                       │  │     TUI       │  │   │
│  ┌─────────────┐      │  └───────────────┘  │   │
│  │ Your Code   │◄────►│  /workspace (mount) │   │
│  │ (mounted)   │      └─────────────────────┘   │
│  └─────────────┘                                │
└─────────────────────────────────────────────────┘
```

1. **Docker container** runs Claude Code with `--dangerously-skip-permissions`
2. **tmux session** inside the container holds the Claude TUI
3. **Python wrapper** sends commands via `docker exec` + `tmux send-keys`
4. **Your project** is mounted at `/workspace` (read-write or read-only)
5. **Auth tokens** are mounted read-only from `~/.claude`

## Safety Notes

⚠️ **The container has full access to your mounted project directory.** Claude can:
- Read all files in the mounted directory
- Modify or delete files
- Run arbitrary bash commands

✅ **The container CANNOT:**
- Access files outside the mounted directory
- Affect your host system
- Persist changes if you use `--rm` or tmpfs
- Exceed resource limits you set

### For Maximum Safety

```bash
# Mount project read-only (Claude can suggest but not edit)
./sandbox-cli.py start --workdir ./project --readonly

# Use a tmpfs (changes are lost when container stops)
./sandbox-cli.py start --workdir ./project --tmpfs

# Copy project into container (changes stay isolated)
./sandbox-cli.py start --workdir ./project --copy
```

## Troubleshooting

### "Claude not authenticated"

Copy your auth from the host:
```bash
# Make sure you've signed into Claude on your host first
claude  # Sign in if needed, then exit

# Auth is stored in ~/.claude - the container mounts this read-only
```

### Container won't start

```bash
# Check if a container is already running
docker ps -a | grep claude-sandbox

# Remove stale container
docker rm -f claude-sandbox
```

### Can't see Claude's output

```bash
# Attach to the tmux session to see what's happening
./sandbox-cli.py attach

# Detach with: Ctrl+B, then D
```

## License

MIT
