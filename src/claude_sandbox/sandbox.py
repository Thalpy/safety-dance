"""
Claude Sandbox - Docker container management for Claude Code.

This module provides a Python interface to run Claude Code inside a Docker
container with full permissions (--dangerously-skip-permissions), controlled
via tmux send-keys.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Literal

__all__ = ["ClaudeSandbox", "SandboxConfig", "SandboxError"]


class SandboxError(Exception):
    """Base exception for sandbox errors."""
    pass


class DockerNotFoundError(SandboxError):
    """Docker is not installed or not running."""
    pass


class ContainerError(SandboxError):
    """Error with the Docker container."""
    pass


@dataclass
class SandboxConfig:
    """Configuration for the Claude sandbox."""
    
    # Container settings
    image: str = "claude-sandbox"
    container_prefix: str = "claude-sandbox"
    
    # Resource limits
    memory_limit: str = "4g"
    cpu_limit: float = 2.0
    pids_limit: int = 256
    
    # Timeouts
    startup_timeout: float = 30.0
    query_timeout: float = 300.0
    poll_interval: float = 0.5
    
    # Paths
    auth_dir: Path = field(default_factory=lambda: Path.home() / ".claude")
    
    # Network
    network: Literal["bridge", "host", "none"] = "bridge"
    
    # Mount options
    readonly: bool = False
    use_tmpfs: bool = False
    copy_project: bool = False


class ClaudeSandbox:
    """
    Run Claude Code in a sandboxed Docker container.
    
    Args:
        workdir: Directory to mount as /workspace in the container
        config: SandboxConfig with container settings
        **kwargs: Override individual config options
    
    Example:
        # One-shot query
        with ClaudeSandbox(workdir="./project") as sandbox:
            output = sandbox.query("explain the codebase")
            print(output)
        
        # Long-running session
        sandbox = ClaudeSandbox(workdir="./project")
        sandbox.start()
        sandbox.send("refactor the auth module")
        time.sleep(30)  # Wait for Claude to work
        print(sandbox.read())
        sandbox.stop()
    """
    
    def __init__(
        self,
        workdir: str | Path,
        config: SandboxConfig | None = None,
        **kwargs,
    ):
        # Merge config with kwargs
        if config is None:
            config = SandboxConfig(**kwargs)
        else:
            # Override config with any kwargs
            for key, value in kwargs.items():
                if hasattr(config, key):
                    setattr(config, key, value)
        
        self.config = config
        self.workdir = Path(workdir).resolve()
        self.container_name = f"{config.container_prefix}-{uuid.uuid4().hex[:8]}"
        self._running = False
        
        # Validate
        self._check_docker()
        if not self.workdir.exists():
            raise SandboxError(f"Workdir does not exist: {self.workdir}")
    
    def _check_docker(self):
        """Verify Docker is available."""
        if not shutil.which("docker"):
            raise DockerNotFoundError("Docker not found in PATH")
        
        result = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise DockerNotFoundError("Docker daemon not running")
    
    def _run_docker(self, *args, check: bool = True, **kwargs) -> subprocess.CompletedProcess:
        """Run a docker command."""
        cmd = ["docker", *args]
        result = subprocess.run(cmd, capture_output=True, text=True, **kwargs)
        if check and result.returncode != 0:
            raise ContainerError(f"Docker command failed: {result.stderr}")
        return result
    
    def _build_run_command(self) -> list[str]:
        """Build the docker run command."""
        cmd = [
            "docker", "run", "-d",
            "--name", self.container_name,
            # Resource limits
            f"--memory={self.config.memory_limit}",
            f"--cpus={self.config.cpu_limit}",
            f"--pids-limit={self.config.pids_limit}",
            # Network
            f"--network={self.config.network}",
        ]
        
        # Mount workdir
        mount_mode = "ro" if self.config.readonly else "rw"
        if self.config.use_tmpfs:
            # Copy to tmpfs - changes are ephemeral
            cmd.extend(["--tmpfs", "/workspace:size=1g"])
            # We'll copy files in after starting
        else:
            cmd.extend(["-v", f"{self.workdir}:/workspace:{mount_mode}"])
        
        # Mount auth (always read-only)
        if self.config.auth_dir.exists():
            cmd.extend(["-v", f"{self.config.auth_dir}:/root/.claude:ro"])
        
        # Image and mode
        cmd.extend([self.config.image, "interactive"])
        
        return cmd
    
    def start(self):
        """Start the sandbox container."""
        if self._running:
            raise ContainerError("Sandbox is already running")
        
        # Build and run container
        cmd = self._build_run_command()
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode != 0:
            raise ContainerError(f"Failed to start container: {result.stderr}")
        
        # If using tmpfs, copy project files in
        if self.config.use_tmpfs:
            self._run_docker(
                "cp", f"{self.workdir}/.", f"{self.container_name}:/workspace/"
            )
        
        # Wait for Claude to start
        self._wait_for_ready()
        self._running = True
    
    def _wait_for_ready(self):
        """Wait for Claude TUI to be ready."""
        deadline = time.time() + self.config.startup_timeout
        
        while time.time() < deadline:
            # Check if tmux session exists
            result = self._run_docker(
                "exec", self.container_name,
                "tmux", "has-session", "-t", "claude",
                check=False,
            )
            if result.returncode == 0:
                # Give Claude a moment to initialize
                time.sleep(1)
                return
            time.sleep(0.5)
        
        raise ContainerError("Timeout waiting for Claude to start")
    
    def stop(self):
        """Stop and remove the sandbox container."""
        if not self._running:
            return
        
        # If using tmpfs and not readonly, offer to copy files back
        if self.config.use_tmpfs and not self.config.readonly:
            # Could add a flag to auto-copy changes back
            pass
        
        self._run_docker("stop", self.container_name, check=False)
        self._run_docker("rm", self.container_name, check=False)
        self._running = False
    
    def send(self, message: str):
        """Send a message to Claude."""
        if not self._running:
            raise ContainerError("Sandbox is not running")
        
        # Escape message for tmux
        # tmux send-keys interprets some characters specially
        escaped = message.replace("\\", "\\\\").replace(";", "\\;")
        
        self._run_docker(
            "exec", self.container_name,
            "tmux", "send-keys", "-t", "claude", escaped, "Enter"
        )
    
    def read(self, lines: int = 1000) -> str:
        """Read the current Claude TUI output."""
        if not self._running:
            raise ContainerError("Sandbox is not running")
        
        result = self._run_docker(
            "exec", self.container_name,
            "tmux", "capture-pane", "-t", "claude", "-p", "-S", f"-{lines}"
        )
        return result.stdout
    
    def is_idle(self, idle_seconds: float = 2.0) -> bool:
        """
        Check if Claude appears to be idle (output hasn't changed).
        
        Args:
            idle_seconds: How long output must be stable to be considered idle
        
        Returns:
            True if Claude seems to be waiting for input
        """
        output1 = self.read()
        time.sleep(idle_seconds)
        output2 = self.read()
        return output1 == output2
    
    def wait_for_idle(self, timeout: float = 300.0, poll_interval: float = 2.0) -> str:
        """
        Wait until Claude stops producing output.
        
        Args:
            timeout: Maximum time to wait
            poll_interval: How often to check for changes
        
        Returns:
            Final output from Claude
        """
        deadline = time.time() + timeout
        last_output = ""
        stable_count = 0
        
        while time.time() < deadline:
            output = self.read()
            
            if output == last_output:
                stable_count += 1
                if stable_count >= 2:  # Output stable for 2 consecutive checks
                    return output
            else:
                stable_count = 0
                last_output = output
            
            time.sleep(poll_interval)
        
        raise ContainerError("Timeout waiting for Claude to finish")
    
    def query(self, prompt: str, wait: bool = True, timeout: float | None = None) -> str:
        """
        Send a query and optionally wait for the response.
        
        Args:
            prompt: The prompt to send to Claude
            wait: Whether to wait for Claude to finish responding
            timeout: Override timeout for this query
        
        Returns:
            Claude's response (if wait=True) or current output (if wait=False)
        """
        self.send(prompt)
        
        if wait:
            timeout = timeout or self.config.query_timeout
            return self.wait_for_idle(timeout=timeout)
        else:
            return self.read()
    
    def query_oneshot(self, prompt: str) -> str:
        """
        Run a single query using -p mode (no TUI, faster).
        
        Starts a fresh container, runs the query, returns output, stops.
        Does not use the tmux-based interactive mode.
        """
        cmd = [
            "docker", "run", "--rm",
            f"--memory={self.config.memory_limit}",
            f"--cpus={self.config.cpu_limit}",
            f"--network={self.config.network}",
            "-v", f"{self.workdir}:/workspace:{'ro' if self.config.readonly else 'rw'}",
        ]
        
        if self.config.auth_dir.exists():
            cmd.extend(["-v", f"{self.config.auth_dir}:/root/.claude:ro"])
        
        cmd.extend([self.config.image, "query", prompt])
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=self.config.query_timeout,
        )
        
        if result.returncode != 0:
            raise ContainerError(f"Query failed: {result.stderr}")
        
        # Try to parse JSON output
        try:
            data = json.loads(result.stdout)
            if isinstance(data, dict):
                # Extract text from Claude's response format
                if "result" in data:
                    return data["result"]
                if "message" in data:
                    content = data["message"].get("content", [])
                    texts = [b.get("text", "") for b in content if b.get("type") == "text"]
                    return "".join(texts)
            return result.stdout
        except json.JSONDecodeError:
            return result.stdout
    
    def stream(self, prompt: str) -> Iterator[str]:
        """
        Stream a query response (yields chunks as they arrive).
        
        Uses -p mode with stream-json output format.
        """
        cmd = [
            "docker", "run", "--rm",
            f"--memory={self.config.memory_limit}",
            f"--cpus={self.config.cpu_limit}",
            f"--network={self.config.network}",
            "-v", f"{self.workdir}:/workspace:{'ro' if self.config.readonly else 'rw'}",
        ]
        
        if self.config.auth_dir.exists():
            cmd.extend(["-v", f"{self.config.auth_dir}:/root/.claude:ro"])
        
        cmd.extend([self.config.image, "stream", prompt])
        
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        
        try:
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                
                try:
                    data = json.loads(line)
                    # Extract text from streaming events
                    if data.get("type") == "content_block_delta":
                        delta = data.get("delta", {})
                        if delta.get("type") == "text_delta":
                            yield delta.get("text", "")
                except json.JSONDecodeError:
                    yield line
        finally:
            proc.wait()
    
    def attach(self):
        """
        Attach to the Claude TUI interactively.
        
        This replaces the current terminal with the Claude TUI.
        Detach with Ctrl+B, then D.
        """
        if not self._running:
            raise ContainerError("Sandbox is not running")
        
        # This needs to be interactive, so we use os.execvp
        os.execvp("docker", [
            "docker", "exec", "-it",
            self.container_name,
            "tmux", "attach", "-t", "claude"
        ])
    
    def copy_out(self, dest: str | Path):
        """Copy the /workspace from container to a destination."""
        if not self._running:
            raise ContainerError("Sandbox is not running")
        
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        
        self._run_docker(
            "cp", f"{self.container_name}:/workspace/.", str(dest)
        )
    
    # Context manager support
    def __enter__(self):
        self.start()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()
        return False
