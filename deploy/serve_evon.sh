#!/usr/bin/env bash
# =============================================================================
# Cloud GPU Launch Script for Gnani Evon v3.3 (gnani/gnani-evon-v3.3-30B-A3B)
# Supports: vLLM (default, recommended) or SGLang
# Run ONLY on a cloud GPU machine (e.g. 1x A100 80GB / H100 or 2x L40S 48GB).
# =============================================================================
set -euo pipefail

ENGINE="${1:-vllm}"
MODEL_ID="${RAKSHA_LLM_MODEL:-gnani/gnani-evon-v3.3-30B-A3B}"
PORT="${EVON_PORT:-8000}"
TP_SIZE="${EVON_TP_SIZE:-1}"

if [[ -z "${HF_TOKEN:-}" ]]; then
  echo "ERROR: HF_TOKEN is not set. Export your Hugging Face token before starting." >&2
  exit 1
fi

export HUGGING_FACE_HUB_TOKEN="$HF_TOKEN"

if [[ "$ENGINE" == "sglang" ]]; then
  echo "Starting Gnani Evon v3.3 via SGLang on port ${PORT} (TP=${TP_SIZE})..."
  exec python3 -m sglang.launch_server \
    --model-path "$MODEL_ID" \
    --host 0.0.0.0 \
    --port "$PORT" \
    --tp "$TP_SIZE" \
    --dtype bfloat16 \
    --context-length 8192 \
    --trust-remote-code
else
  echo "Starting Gnani Evon v3.3 via vLLM on port ${PORT} (TP=${TP_SIZE})..."
  exec vllm serve "$MODEL_ID" \
    --host 0.0.0.0 \
    --port "$PORT" \
    --tensor-parallel-size "$TP_SIZE" \
    --dtype bfloat16 \
    --max-model-len 8192 \
    --gpu-memory-utilization 0.92 \
    --trust-remote-code
fi
