# HIK AI

A lightweight, offline-first, autonomous AI operating assistant optimized for Apple M1 (8GB RAM).

## Features (Phase 1 — Core MVP)

- **Wake Word Activation** — "Hey Jarvis" (custom "Hey HIK" coming soon)
- **Voice Conversation** — Real-time streaming voice interaction
- **Local LLM** — Powered by Ollama (llama3.2:3b, fully offline)
- **System Control** — Open/close apps via AppleScript
- **Streaming TTS** — Speaks while still thinking (sentence-by-sentence)
- **Resource Manager** — Aggressive RAM monitoring to prevent swap

## Requirements

- Python 3.11+
- macOS (Apple Silicon) or Windows 10/11
- [Ollama](https://ollama.com) installed and running

## Quick Start

### 1. Install Ollama & Pull Model

```bash
# Install Ollama from https://ollama.com
# Then pull the lightweight model:
ollama pull llama3.2:3b
```

### 2. Set Up Python Environment

```bash
cd HIK
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Run HIK

```bash
python main.py
```

### 4. Usage

1. Wait for "HIK online. I'm ready."
2. Say **"Hey Jarvis"** (wake word)
3. Wait for "Yes?"
4. Speak your command or question
5. HIK will respond via voice

## Architecture

```
Wake Word → Audio Router → STT → Intent Router → LLM/Tool → Streaming Buffer → TTS
```

## Project Structure

```
HIK/
├── hik_core/          # Orchestrator, Event Bus, Resource Manager
├── hik_voice/         # Audio Router, Wake Word, STT, TTS, Streaming Buffer
├── hik_agents/        # Reasoning Agent, Intent Router
├── hik_tools/         # System Tools (AppleScript)
├── hik_memory/        # Phase 2: FAISS + SQLite
├── hik_automation/    # Phase 2: Browser + Desktop
├── hik_vision/        # Phase 4: OCR + Vision
├── hik_ui/            # Future: Desktop UI
└── main.py            # Entry point
```

## RAM Usage Target

| Component       | RAM    |
|----------------|--------|
| macOS           | ~2.5GB |
| Ollama (3B Q4)  | ~2.0GB |
| Faster-Whisper  | ~150MB |
| Python + HIK    | ~100MB |
| **Total**       | **~4.8GB** |

Leaves ~3GB headroom for other apps.

## License

Open Source — Free to use and modify.
