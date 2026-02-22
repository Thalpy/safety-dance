#!/bin/bash
# Claude Sandbox entrypoint
# Modes:
#   interactive - Start Claude TUI in tmux (default)
#   query "prompt" - Run a single query and exit
#   shell - Just start a shell (for debugging)

set -e

MODE="${1:-interactive}"
shift || true

case "$MODE" in
    interactive)
        # Start Claude in a tmux session
        echo "Starting Claude Code in tmux session 'claude'..."
        
        # Create tmux session with Claude
        tmux new-session -d -s claude \
            "claude --dangerously-skip-permissions; echo '[Claude exited. Press Enter to restart]'; read; exec bash"
        
        # Keep container running
        echo "Claude is running. Control via:"
        echo "  docker exec <container> tmux send-keys -t claude 'your message' Enter"
        echo "  docker exec <container> tmux capture-pane -t claude -p"
        echo "  docker exec -it <container> tmux attach -t claude"
        
        # Wait forever (container stays alive)
        tail -f /dev/null
        ;;
    
    query)
        # Single query mode - run and exit
        PROMPT="$*"
        if [ -z "$PROMPT" ]; then
            echo "Usage: docker run ... claude-sandbox query 'your prompt here'"
            exit 1
        fi
        
        echo "Running query: $PROMPT"
        exec claude -p --dangerously-skip-permissions --output-format json "$PROMPT"
        ;;
    
    stream)
        # Streaming query mode
        PROMPT="$*"
        if [ -z "$PROMPT" ]; then
            echo "Usage: docker run ... claude-sandbox stream 'your prompt here'"
            exit 1
        fi
        
        exec claude -p --dangerously-skip-permissions --output-format stream-json "$PROMPT"
        ;;
    
    shell)
        # Debug mode - just give a shell
        exec bash
        ;;
    
    *)
        echo "Unknown mode: $MODE"
        echo "Available modes: interactive, query, stream, shell"
        exit 1
        ;;
esac
