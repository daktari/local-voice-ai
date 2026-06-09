<div align="center">
  <img src="./frontend/.github/assets/template-light.webp" alt="App Icon" width="80" />
  <h1>Local Voice AI</h1>
  <p>This project's goal is to enable anyone to easily build a powerful, private, local voice AI agent.</p>
  <p>A full-stack, Dockerized AI voice assistant with speech, text, and voice synthesis delivered via WebRTC powered by <a href="https://docs.livekit.io/agents?utm_source=local-voice-ai">LiveKit Agents</a>.</p>
</div>

## Overview

This repo contains everything needed to run a real-time AI voice assistant locally using:

- **LiveKit** for WebRTC realtime audio + rooms.
- **LiveKit Agents (Python)** to orchestrate the STT → LLM → TTS pipeline.
- **Whisper (via faster-whisper)** for local speech-to-text, exposed via an OpenAI-compatible API.
- **Nemotron Speech** as an optional STT backend.
- **llama.cpp (llama-server)** for running local LLMs (OpenAI-compatible API).
- **Kokoro** for text-to-speech voice synthesis.
- **Next.js + Tailwind** frontend UI.
- Fully containerized via Docker Compose.

## Getting Started

Windows uses the PowerShell command; Linux and OSX use the bash command. Both will prompt you to choose CPU or Nvidia GPU.

Windows:
```bash
./compose-up.ps1
```

Mac / Linux:
```bash
chmod +x compose-up.sh
./compose-up.sh
```

Once it's up, visit [http://localhost:3000](http://localhost:3000) in your browser to start chatting.

### Notes on models and resources

- The LLM runs via `llama-server` and auto-downloads from Hugging Face on first boot (no manual model download needed).
- The default repo is `unsloth/Qwen3-4B-Instruct-2507-GGUF` (change `LLAMA_HF_REPO` to use a different model or quant).
- The API exposes the model under an alias (default `qwen3-4b` via `LLAMA_MODEL_ALIAS`); the agent uses that via `LLAMA_MODEL`.
- STT defaults to Whisper (`WHISPER_MODEL_NAME`, `STT_*` env vars).
- Nemotron is available as an optional backend with `--profile nemotron`.
- You can swap out the LLM/STT/TTS URLs to use cloud models if you want (see `livekit_agent/src/agent.py`).
- The first run downloads a lot of data (often tens of GB) for models and supporting libraries. GPU-enabled images are bigger and take longer.
- Installing takes a while. On an i9-14900hx it takes about 10 minutes to get everything ready.
- Ongoing VRAM/RAM usage depends heavily on the model, context size, and GPU offload settings.

### Startup readiness

`llama_cpp` returns 503s while the model is downloading/loading/warming up. Whisper also needs startup time on first boot to download weights. The Compose stack includes healthchecks, and `livekit_agent` waits for both `llama_cpp` and `whisper` to be healthy before starting.

## Architecture

Each service is containerized and communicates over a shared Docker network:

- `livekit`: WebRTC signaling server
- `livekit_agent`: Python agent (LiveKit Agents SDK)
- `whisper`: Speech-to-text (faster-whisper, OpenAI-compatible API)
- `nemotron` (optional profile): Speech-to-text (NVIDIA Nemotron Speech, OpenAI-compatible API)
- `llama_cpp`: Local LLM provider (`llama-server`)
- `kokoro`: TTS engine
- `frontend`: Next.js client UI

## Agent

The agent entrypoint is `livekit_agent/src/agent.py`. It uses the LiveKit Agents OpenAI-compatible plugins to talk to local inference services:

- `openai.STT` → Whisper by default (configurable via `STT_PROVIDER` / `STT_BASE_URL` / `STT_MODEL`)
- Optional `nemotron` profile can be selected as an alternate STT backend.
- `openai.LLM` → `llama_cpp` (`llama-server`)
- `openai.TTS` → the Kokoro container
- `silero.VAD` for voice activity detection

## Environment variables

Example env files:

- `.env` (used by Docker Compose)
- `frontend/.env.example`
- `livekit_agent/.env.example`

For local (non-Docker) development, use `.env.local` files:

- `frontend/.env.local`
- `livekit_agent/.env.local`

### LiveKit URLs (important)

The LiveKit URL is used in two different contexts:

- `LIVEKIT_URL` is the internal, server-to-server address (e.g. `ws://livekit:7880`) used by containers like the agent.
- `NEXT_PUBLIC_LIVEKIT_URL` is the browser-reachable LiveKit address returned by the frontend API (e.g. `ws://localhost:7880`).

The frontend only signs tokens; it does not connect to LiveKit directly. The browser connects using the `serverUrl` returned by `/api/connection-details`, so make sure `NEXT_PUBLIC_LIVEKIT_URL` points to a reachable LiveKit endpoint.

### LLM (llama.cpp) settings

The Compose stack runs `llama-server` with `--hf-repo` so models are fetched automatically and cached on disk:

- `LLAMA_HF_REPO`: Hugging Face repo, optionally with `:quant` (e.g. `unsloth/Qwen3-4B-Instruct-2507-GGUF:q4_k_m`)
- `LLAMA_MODEL_ALIAS`: Name exposed via the API (and returned from `/v1/models`)
- `LLAMA_MODEL`: What the agent requests (should match `LLAMA_MODEL_ALIAS`)
- `LLAMA_BASE_URL`: LLM base URL for the agent (default `http://llama_cpp:11434/v1`)
- `LLAMA_HOST_PORT`: Host port mapping for llama-server (default `11436`)

Models are cached under `inference/llama/models` (mounted into the container as `/models`).

### STT settings (Whisper default)

- `STT_PROVIDER`: `whisper` (default) or `nemotron`
- `STT_BASE_URL`: OpenAI-compatible STT base URL used by the agent
- `STT_MODEL`: STT model id (default `Systran/faster-whisper-small`)
- `STT_API_KEY`: Optional API key for OpenAI-compatible STT servers
- `WHISPER_MODEL_NAME`: Hugging Face model loaded by the Whisper container
- `NEMOTRON_MODEL_NAME`: Hugging Face model id loaded by the Nemotron container
- `NEMOTRON_MODEL_ID`: Model id returned from `/v1/models`

Nemotron is available as a profile-only service:

```bash
docker compose --profile nemotron up
```

When using Nemotron, set:

- `STT_PROVIDER=nemotron`
- `STT_BASE_URL=http://nemotron:8000/v1`
- `STT_MODEL=nemotron-speech-streaming`

## Development

Use `.env.local` files in both `frontend` and `livekit_agent` dirs to set the dev environment variables for the project. This way, you can run either of those with `pnpm dev` or `uv run python src/agent.py dev` and test them without needing to build the Docker projects.

## Rebuild / redeploy

```bash
docker compose down -v --remove-orphans
docker compose up --build
```

## Project structure

```
.
├─ frontend/        # Next.js UI client
├─ inference/       # Local inference services (llama/nemotron/whisper/kokoro)
├─ livekit/         # LiveKit server config
├─ livekit_agent/   # Python voice agent (LiveKit Agents)
├─ docker-compose.yml
└─ docker-compose.gpu.yml
```

## Requirements

- Docker + Docker Compose
- No GPU required (CPU works)
- Recommended RAM: 12GB+

## Credits

- Built with LiveKit: https://livekit.io/
- Uses LiveKit Agents: https://docs.livekit.io/agents/
- STT via NVIDIA Nemotron Speech: https://huggingface.co/nvidia/nemotron-speech-streaming-en-0.6b
- Whisper STT via faster-whisper: https://github.com/SYSTRAN/faster-whisper
- Local LLM via llama.cpp: https://github.com/ggml-org/llama.cpp
- TTS via Kokoro: https://github.com/remsky/kokoro
