# Gnani Evon v3.3 Cloud GPU Deployment Guide (`gnani/gnani-evon-v3.3-30B-A3B`)

## 1. Model Specifications
- **Hugging Face Repository**: `https://huggingface.co/gnani/gnani-evon-v3.3-30B-A3B`
- **Architecture**: Hybrid Mamba–Transformer Mixture-of-Experts (MoE) based on `NVIDIA-Nemotron-3-Nano-30B-A3B-BF16`
- **Parameters**: ~30B total parameters, ~3B active parameters per token
- **Checkpoint Size**: ~63.5 GB (`bfloat16` safetensors)
- **Supported Languages**: English (`en-IN`), Hindi (`hi-IN`), Kannada (`kn-IN`), and 8 additional Indic languages
- **Role in Raksha**: Strictly classification-only fallback for ambiguous utterances (`llm.py`). Deterministic rules (`triage.py`) always run first, and spoken responses come exclusively from `scripts.py`.

## 2. Cloud GPU Hardware Requirements
Do **not** download or run this model on a laptop without a datacenter NVIDIA GPU.

| Configuration | GPU Hardware | VRAM Total | Tensor Parallelism (`TP`) | Notes |
|---|---|---|---|---|
| **Recommended (Single GPU)** | 1× NVIDIA A100 (80 GB) or 1× NVIDIA H100 (80 GB) | 80 GB | `--tensor-parallel-size 1` | Fits 63.5 GB BF16 weights + KV cache comfortably |
| **Multi-GPU Alternative** | 2× NVIDIA L40S (48 GB) or 2× NVIDIA A100 (40 GB) | 80–96 GB | `--tensor-parallel-size 2` | Splits weights across 2 GPUs |

## 3. Hugging Face Authentication
1. Visit `https://huggingface.co/gnani/gnani-evon-v3.3-30B-A3B` while logged into your Hugging Face account and accept any repository license/gating terms if prompted.
2. Create a read-only User Access Token at `https://huggingface.co/settings/tokens`.
3. Set `HF_TOKEN` on your cloud GPU host (and in `.env` if authenticating against a protected inference gateway).

## 4. Launching on Cloud GPU Host

### Option A: vLLM (Recommended per Official Model Card, `vllm >= 0.12.0`)
```bash
pip install -U "vllm>=0.12.0"
export HF_TOKEN="your_hf_token_here"
bash deploy/serve_evon.sh vllm
```

### Option B: SGLang
```bash
pip install -U sglang
export HF_TOKEN="your_hf_token_here"
bash deploy/serve_evon.sh sglang
```

### Option C: Docker Compose
```bash
export HF_TOKEN="your_hf_token_here"
docker compose -f deploy/docker-compose.evon.yml up -d
```

## 5. Connecting Raksha to the Deployed Endpoint
In `.env` (copied from `.env.example`):
```ini
RAKSHA_LLM_URL=http://<CLOUD_GPU_HOST>:8000/v1/chat/completions
RAKSHA_LLM_MODEL=gnani/gnani-evon-v3.3-30B-A3B
RAKSHA_LLM_API_KEY=
RAKSHA_LLM_TIMEOUT=4
```
If the endpoint is unreachable or `RAKSHA_LLM_URL` is left empty, Raksha automatically operates using its deterministic multilingual rule engine (`triage.py`) and human dispatcher escalation.
