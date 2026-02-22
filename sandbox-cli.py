#!/usr/bin/env python3
"""
Claude Sandbox CLI - Control Claude Code running in a Docker container.

Usage:
    ./sandbox-cli.py start --workdir ./project
    ./sandbox-cli.py send "explain this codebase"
    ./sandbox-cli.py read
    ./sandbox-cli.py attach
    ./sandbox-cli.py stop
    
    # Or one-shot:
    ./sandbox-cli.py query "refactor the auth module" --workdir ./project
"""

import argparse
import json
import sys
import time
from pathlib import Path

# Add src to path for development
sys.path.insert(0, str(Path(__file__).parent / "src"))

from claude_sandbox import ClaudeSandbox, SandboxConfig, SandboxError


# State file to track running container
STATE_FILE = Path.home() / ".claude-sandbox-state.json"


def load_state() -> dict:
    """Load the current sandbox state."""
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {}


def save_state(state: dict):
    """Save the sandbox state."""
    STATE_FILE.write_text(json.dumps(state, indent=2))


def clear_state():
    """Clear the sandbox state."""
    if STATE_FILE.exists():
        STATE_FILE.unlink()


def get_running_sandbox() -> ClaudeSandbox | None:
    """Get the currently running sandbox, if any."""
    state = load_state()
    if not state:
        return None
    
    try:
        sandbox = ClaudeSandbox(
            workdir=state["workdir"],
            container_prefix="claude-sandbox",
        )
        sandbox.container_name = state["container_name"]
        sandbox._running = True
        return sandbox
    except Exception:
        clear_state()
        return None


def cmd_start(args):
    """Start a new sandbox."""
    existing = get_running_sandbox()
    if existing:
        print(f"Sandbox already running: {existing.container_name}")
        print("Run 'sandbox-cli.py stop' first.")
        sys.exit(1)
    
    config = SandboxConfig(
        memory_limit=args.memory,
        cpu_limit=args.cpus,
        readonly=args.readonly,
        use_tmpfs=args.tmpfs,
        network=args.network,
    )
    
    sandbox = ClaudeSandbox(workdir=args.workdir, config=config)
    
    print(f"Starting sandbox for {args.workdir}...")
    sandbox.start()
    
    # Save state
    save_state({
        "container_name": sandbox.container_name,
        "workdir": str(sandbox.workdir),
    })
    
    print(f"✓ Sandbox running: {sandbox.container_name}")
    print()
    print("Commands:")
    print("  ./sandbox-cli.py send 'your message'  - Send to Claude")
    print("  ./sandbox-cli.py read                 - Read Claude's output")
    print("  ./sandbox-cli.py attach               - Attach to TUI")
    print("  ./sandbox-cli.py stop                 - Stop sandbox")


def cmd_stop(args):
    """Stop the running sandbox."""
    sandbox = get_running_sandbox()
    if not sandbox:
        print("No sandbox running.")
        return
    
    print(f"Stopping {sandbox.container_name}...")
    sandbox.stop()
    clear_state()
    print("✓ Sandbox stopped.")


def cmd_send(args):
    """Send a message to Claude."""
    sandbox = get_running_sandbox()
    if not sandbox:
        print("No sandbox running. Start one with: ./sandbox-cli.py start --workdir ./project")
        sys.exit(1)
    
    message = " ".join(args.message)
    sandbox.send(message)
    print(f"→ Sent: {message[:100]}{'...' if len(message) > 100 else ''}")
    
    if args.wait:
        print("Waiting for response...")
        output = sandbox.wait_for_idle(timeout=args.timeout)
        print(output)


def cmd_read(args):
    """Read Claude's current output."""
    sandbox = get_running_sandbox()
    if not sandbox:
        print("No sandbox running.")
        sys.exit(1)
    
    output = sandbox.read(lines=args.lines)
    print(output)


def cmd_attach(args):
    """Attach to the Claude TUI."""
    sandbox = get_running_sandbox()
    if not sandbox:
        print("No sandbox running.")
        sys.exit(1)
    
    print("Attaching to Claude TUI...")
    print("(Detach with: Ctrl+B, then D)")
    print()
    sandbox.attach()  # This replaces the process


def cmd_query(args):
    """One-shot query (start, query, stop)."""
    message = " ".join(args.message)
    
    config = SandboxConfig(
        memory_limit=args.memory,
        cpu_limit=args.cpus,
        readonly=args.readonly,
        network=args.network,
    )
    
    sandbox = ClaudeSandbox(workdir=args.workdir, config=config)
    
    if args.stream:
        # Streaming mode
        print(f"[Streaming query: {message[:50]}{'...' if len(message) > 50 else ''}]")
        print()
        for chunk in sandbox.stream(message):
            print(chunk, end="", flush=True)
        print()
    else:
        # One-shot mode
        print(f"[Running query: {message[:50]}{'...' if len(message) > 50 else ''}]")
        print()
        output = sandbox.query_oneshot(message)
        print(output)


def cmd_status(args):
    """Show sandbox status."""
    sandbox = get_running_sandbox()
    if sandbox:
        print(f"✓ Sandbox running")
        print(f"  Container: {sandbox.container_name}")
        print(f"  Workdir:   {sandbox.workdir}")
    else:
        print("No sandbox running.")


def main():
    parser = argparse.ArgumentParser(
        description="Claude Sandbox CLI - Run Claude Code safely in Docker",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", help="Command to run")
    
    # Common arguments
    def add_common_args(p):
        p.add_argument("--memory", default="4g", help="Memory limit (default: 4g)")
        p.add_argument("--cpus", type=float, default=2.0, help="CPU limit (default: 2.0)")
        p.add_argument("--network", default="bridge", choices=["bridge", "host", "none"],
                       help="Network mode (default: bridge)")
    
    def add_workdir_arg(p):
        p.add_argument("--workdir", "-w", default=".", help="Working directory (default: .)")
    
    # start
    p_start = subparsers.add_parser("start", help="Start a new sandbox")
    add_common_args(p_start)
    add_workdir_arg(p_start)
    p_start.add_argument("--readonly", "-r", action="store_true", help="Mount workdir read-only")
    p_start.add_argument("--tmpfs", action="store_true", help="Use tmpfs (ephemeral changes)")
    p_start.set_defaults(func=cmd_start)
    
    # stop
    p_stop = subparsers.add_parser("stop", help="Stop the running sandbox")
    p_stop.set_defaults(func=cmd_stop)
    
    # send
    p_send = subparsers.add_parser("send", help="Send a message to Claude")
    p_send.add_argument("message", nargs="+", help="Message to send")
    p_send.add_argument("--wait", "-w", action="store_true", help="Wait for response")
    p_send.add_argument("--timeout", "-t", type=float, default=300, help="Wait timeout (seconds)")
    p_send.set_defaults(func=cmd_send)
    
    # read
    p_read = subparsers.add_parser("read", help="Read Claude's current output")
    p_read.add_argument("--lines", "-n", type=int, default=1000, help="Number of lines to read")
    p_read.set_defaults(func=cmd_read)
    
    # attach
    p_attach = subparsers.add_parser("attach", help="Attach to Claude TUI")
    p_attach.set_defaults(func=cmd_attach)
    
    # query (one-shot)
    p_query = subparsers.add_parser("query", help="One-shot query (no persistent session)")
    p_query.add_argument("message", nargs="+", help="Query to run")
    add_common_args(p_query)
    add_workdir_arg(p_query)
    p_query.add_argument("--readonly", "-r", action="store_true", help="Mount workdir read-only")
    p_query.add_argument("--stream", "-s", action="store_true", help="Stream output")
    p_query.set_defaults(func=cmd_query)
    
    # status
    p_status = subparsers.add_parser("status", help="Show sandbox status")
    p_status.set_defaults(func=cmd_status)
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    try:
        args.func(args)
    except SandboxError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(130)


if __name__ == "__main__":
    main()
