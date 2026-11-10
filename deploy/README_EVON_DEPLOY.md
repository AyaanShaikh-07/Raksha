# Gnani Evon v3.3 Cloud GPU Deployment Guide (`gnani/gnani-evon-v3.3-30B-A3B`)

> **Status: NOT DEPLOYED.** Evon is an optional classification fallback. It has never been run for this
> project and has only been tested against mocks. Raksha does not need it: with `RAKSHA_LLM_URL` empty,
> the rule-based triage decides, and calls the rules cannot classify confidently are flagged for a human
> rather than guessed. Deploying it needs a cloud GPU (cost) and explicit approval.
>
> The launch script is [`serve_evon.sh`](serve_evon.sh) (there are no `start_evon_*.sh` scripts).

## 1. Model

- **Hugging Face Repository**: `https://huggingface.co/gnani/gnani-evon-v3.3-30B-A3B`
- **Architecture, size, supported languages and hardware requirements**: see the model card before
  provisioning. Not verified by this project.
- **Role in Raksha**: Strictly classification-only fallback for ambiguous utterances (`llm.py`). Deterministic rules (`triage.py`) always run first, and spoken responses come exclusively from `scripts.py`.

## 2. Hardware
Do **not** download or run this model on a laptop without a datacenter NVIDIA GPU. Size the GPU from the
model card. `serve_evon.sh` reads the tensor-parallel size from `EVON_TP_SIZE` (default `1`).

## 3. Hugging Face Authentication
1. Visit `https://huggingface.co/gnani/gnani-evon-v3.3-30B-A3B` while logged into your Hugging Face account and accept any repository license/gating terms if prompted.
2. Create a read-only User Access Token at `https://huggingface.co/settings/tokens`.
3. Set `HF_TOKEN` on your cloud GPU host (and in `.env` if authenticating against a protected inference gateway).

## 4. Launching on Cloud GPU Host

### Option A: vLLM (default in `serve_evon.sh`)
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
