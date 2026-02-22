"""
Claude Sandbox - Run Claude Code in a Docker container with full permissions.

Example:
    from claude_sandbox import ClaudeSandbox
    
    with ClaudeSandbox(workdir="./my-project") as sandbox:
        response = sandbox.query("explain this codebase")
        print(response)
"""

from .sandbox import ClaudeSandbox, SandboxConfig, SandboxError

__version__ = "0.1.0"
__all__ = ["ClaudeSandbox", "SandboxConfig", "SandboxError"]
