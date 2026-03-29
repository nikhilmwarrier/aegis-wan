set shell := ["bash", "-c"]

session := "app-stack"
# Capture the directory where you are running 'just'
root    := invocation_directory()

# Start everything in parallel across tmux windows
up:
    @# Kill existing session if it exists to avoid 'session already exists' errors
    @tmux kill-session -t {{session}} 2>/dev/null || true
    
    @# Create the session and the first window (router)
    @tmux new-session -d -s {{session}} -n "router" -c "{{root}}" "just router_up"
    
    @# Create subsequent windows, explicitly setting the start directory for each
    @tmux new-window -t {{session}} -n "gps" -c "{{root}}" "just gps_up"
    @tmux new-window -t {{session}} -n "frontend" -c "{{root}}" "just frontend_up"
    @tmux new-window -t {{session}} -n "predictor" -c "{{root}}" "just predictor_up"
    @tmux new-window -t {{session}} -n "docker" -c "{{root}}" "just docker_up"
    
    @# Finally, attach to the session
    @tmux attach-session -t {{session}}

[working-directory: "router/apiserver"]
router_up:
    uv run main.py

[working-directory: "vessel-gps"]
gps_up:
    uv run uvicorn main:app --port=8001

[working-directory: "frontend"]
frontend_up:
    pnpm run dev

[working-directory: "predictor"]
predictor_up:
    uv run app.py

[working-directory: "prometheus"]
docker_up:
    docker compose up

[working-directory: "prometheus"]
docker_down:
    docker compose down
