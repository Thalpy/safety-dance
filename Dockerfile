# Claude Sandbox - Run Claude Code with full permissions in isolation
#
# Build:  docker build -t claude-sandbox .
# Run:    docker run -it --rm -v $(pwd):/workspace -v ~/.claude:/root/.claude:ro claude-sandbox

FROM node:20-slim

# Install dependencies
RUN apt-get update && apt-get install -y \
    tmux \
    git \
    curl \
    jq \
    ripgrep \
    && rm -rf /var/lib/apt/lists/*

# Install Claude Code CLI
RUN npm install -g @anthropic-ai/claude-code

# Create workspace directory
WORKDIR /workspace

# Copy entrypoint script
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Default environment
ENV CLAUDE_DANGEROUS_MODE=1
ENV TERM=xterm-256color

# Expose nothing by default (tmux control is via docker exec)
# But we expose 8080 in case someone wants to add a web bridge later
EXPOSE 8080

ENTRYPOINT ["/entrypoint.sh"]
CMD ["interactive"]
