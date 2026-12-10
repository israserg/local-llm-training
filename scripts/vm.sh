#!/bin/bash
# Usage: ./scripts/vm.sh start|stop|status|ssh|deploy|tunnel
set -euo pipefail
source "$(dirname "$0")/../env.sh"
at=(--project="$GCP_PROJECT_ID" --zone="$GCP_ZONE")

status() { gcloud compute instances describe "$VM_NAME" "${at[@]}" --format="value(status)"; }

case "${1:-}" in
  start)
    if ! gcloud compute instances start "$VM_NAME" "${at[@]}"; then
      echo "Start failed. If the error mentions resources or capacity, Spot capacity is sold out in $GCP_ZONE: retry later." >&2
      exit 1
    fi
    ;;
  stop)
    gcloud compute instances stop "$VM_NAME" "${at[@]}"
    echo "Status: $(status) (the disk is still billed)"
    ;;
  status) status ;;
  ssh) gcloud compute ssh "$VM_NAME" "${at[@]}" --tunnel-through-iap ;;
  deploy)
    cd "$(dirname "$0")/.."
    gcloud compute ssh "$VM_NAME" "${at[@]}" --tunnel-through-iap --command="rm -rf ~/llm-app"
    gcloud compute scp --recurse app "$VM_NAME":llm-app "${at[@]}" --tunnel-through-iap
    files="-f compose.yaml"
    if [ "${TF_VAR_gpu:-false}" = true ]; then files="$files -f compose.gpu.yaml"; fi
    model="${MODEL:-qwen3.5:4b}"
    gcloud compute ssh "$VM_NAME" "${at[@]}" --tunnel-through-iap --command="cd ~/llm-app && sudo docker compose -p llm $files up -d --build && until sudo docker compose -p llm exec -T ollama ollama list >/dev/null 2>&1; do sleep 2; done && sudo docker compose -p llm exec -T ollama ollama pull $model"
    ;;
  tunnel)
    echo "App: http://localhost:8888  (Ctrl+C closes the tunnel)"
    gcloud compute ssh "$VM_NAME" "${at[@]}" --tunnel-through-iap -- -N -L 8888:localhost:8080
    ;;
  *) echo "Usage: $0 start|stop|status|ssh|deploy|tunnel" >&2; exit 1 ;;
esac
