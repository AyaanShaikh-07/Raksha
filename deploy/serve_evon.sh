#!/usr/bin/env bash
# =============================================================================
# Launch Gnani Evon v3.3 (gnani/gnani-evon-v3.3-30B-A3B) without Docker on a cloud GPU host.
# Engines: vLLM (default) or SGLang.  Usage: bash deploy/serve_evon.sh [vllm|sglang]
# Requires: HF_TOKEN (account with approved model access) and EVON_API_KEY (random API key).
# Binds to 127.0.0.1 by default; put an HTTPS reverse proxy in front. Do not expose the port publicly.
# =============================================================================
set -euo pipefail

ENGINE="${1:-vllm}"
MODEL_ID="${RAKSHA_LLM_MODEL:-gnani/gnani-evon-v3.3-30B-A3B}"
HOST="${EVON_HOST:-127.0.0.1}"
PORT="${EVON_PORT:-8000}"
TP_SIZE="${EVON_TP_SIZE:-1}"

if [[ -z "${HF_TOKEN:-}" ]]; then
  echo "ERROR: HF_TOKEN is not set. Export a Hugging Face token whose account has access to ${MODEL_ID}." >&2
  exit 1
fi
if [[ -z "${EVON_API_KEY:-}" ]]; then
  echo "ERROR: EVON_API_KEY is not set. Generate one, e.g.: export EVON_API_KEY=\"\$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')\"" >&2
  exit 1
fi

export HUGGING_FACE_HUB_TOKEN="$HF_TOKEN"

if [[ "$ENGINE" == "sglang" ]]; then
  echo "Starting ${MODEL_ID} via SGLang on ${HOST}:${PORT} (TP=${TP_SIZE}, API key required)..."
  exec python3 -m sglang.launch_server \
    --model-path "$MODEL_ID" \
    --host "$HOST" \
    --port "$PORT" \
    --tp "$TP_SIZE" \
    --dtype bfloat16 \
    --context-length 8192 \
    --api-key "$EVON_API_KEY" \
    --trust-remote-code
else
  echo "Starting ${MODEL_ID} via vLLM on ${HOST}:${PORT} (TP=${TP_SIZE}, API key required)..."
  export VLLM_API_KEY="$EVON_API_KEY"   # read by vLLM; keeps the key off the command line
  exec vllm serve "$MODEL_ID" \
    --host "$HOST" \
    --port "$PORT" \
    --tensor-parallel-size "$TP_SIZE" \
    --dtype bfloat16 \
    --max-model-len 8192 \
    --gpu-memory-utilization 0.92 \
    --trust-remote-code
fi
