# HIK AI v4.0 — Complete Project Documentation

> **Autonomous AI Operating Assistant**
> Offline-First • Voice-Controlled • Low-Memory • macOS-Optimized

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Directory Structure](#2-directory-structure)
3. [System Architecture](#3-system-architecture)
4. [Module-by-Module Breakdown](#4-module-by-module-breakdown)
5. [Voice Pipeline — Detailed Flow](#5-voice-pipeline--detailed-flow)
6. [Intent Classification System](#6-intent-classification-system)
7. [Database Design](#7-database-design)
8. [LLM Integration](#8-llm-integration)
9. [GUI (Electron) Architecture](#9-gui-electron-architecture)
10. [Configuration Reference](#10-configuration-reference)
11. [RAM Budget & Resource Management](#11-ram-budget--resource-management)
12. [Execution Lifecycle](#12-execution-lifecycle)
13. [Technology Stack](#13-technology-stack)

---

## 1. Project Overview

**HIK AI** is a lightweight, offline-first, voice-controlled AI operating assistant designed for Apple M1 MacBooks with 8GB RAM. It acts as an autonomous desktop assistant that can:

- **Listen** for a wake word ("Hey Jarvis") using a local ONNX neural network
- **Understand** natural language commands via offline speech-to-text (Faster-Whisper)
- **Think** using a local LLM (Ollama / llama3.2:3b) running entirely on-device
- **Act** by controlling macOS system functions (apps, volume, brightness, files, timers)
- **See** the screen via OCR and object detection
- **Remember** conversations and user preferences via SQLite + vector memory
- **Speak** responses using native macOS TTS (zero additional RAM)
- **Plan** and execute complex multi-step tasks autonomously

### Key Design Principles

| Principle | Implementation |
|---|---|
| **Offline-First** | All core features work without internet. Wake word, STT, LLM, TTS — all local. |
| **Low Memory** | Total RAM budget ~4.8GB. Aggressive model unloading. Quantized models (int8). |
| **Real-Time** | Streaming TTS (speaks before full response is generated). ~1ms wake word latency. |
| **Modular** | 8 independent Python packages. Clean separation of concerns. |
| **Fault-Tolerant** | Best-effort memory, graceful error recovery, automatic model reloading. |

---

## 2. Directory Structure

```
HIK/
├── main.py                          # Entry point — bootstraps everything
├── requirements.txt                 # Python dependencies
├── README.md                        # Project overview
├── .gitignore
│
├── hik_core/                        # Core orchestration & infrastructure
│   ├── __init__.py
│   ├── config.py                    # Centralized configuration (all parameters)
│   ├── orchestrator.py              # The BRAIN — coordinates all subsystems (~807 lines)
│   ├── event_bus.py                 # Async pub/sub event system
│   ├── state_manager.py             # State machine (IDLE → LISTENING → THINKING → ...)
│   ├── resource_manager.py          # RAM watchdog — prevents swap pressure
│   ├── websocket_server.py          # Python ↔ Electron GUI bridge
│   ├── logger.py                    # Structured logging setup (structlog)
│   ├── error_recovery.py            # Error recovery utilities
│   └── task_queue.py                # Task queuing system
│
├── hik_voice/                       # Voice I/O pipeline
│   ├── __init__.py
│   ├── audio_router.py              # Microphone management + echo prevention
│   ├── wakeword.py                  # Wake word detection (OpenWakeWord/ONNX)
│   ├── stt.py                       # Speech-to-text (Faster-Whisper)
│   ├── tts.py                       # Text-to-speech (macOS `say` command)
│   └── streaming_buffer.py          # Sentence-chunked streaming TTS buffer
│
├── hik_agents/                      # AI reasoning & intent classification
│   ├── __init__.py
│   ├── intent_router.py             # Regex-based intent classification (offline)
│   ├── reasoning_agent.py           # Streaming LLM conversation handler
│   ├── planner.py                   # Multi-step task planner (LLM-powered)
│   └── workflow_engine.py           # Executes multi-step plans with tool access
│
├── hik_tools/                       # System-level tools & OS integration
│   ├── __init__.py
│   ├── system_tools.py              # Volume, brightness, apps, notifications
│   ├── file_tools.py                # File/directory CRUD with safety checks
│   └── search_tools.py              # DuckDuckGo web search (HTTP API)
│
├── hik_memory/                      # Persistent memory & knowledge
│   ├── __init__.py
│   ├── episodic_memory.py           # SQLite-based conversation/task storage
│   ├── semantic_memory.py           # High-level memory coordinator
│   ├── vector_store.py              # FAISS vector similarity search
│   ├── retrieval.py                 # Context-enriched LLM prompt builder
│   └── summarizer.py                # LLM-powered conversation summarizer
│
├── hik_vision/                      # Screen reading & computer vision
│   ├── __init__.py
│   ├── screen_capture.py            # macOS/Windows screenshot capture
│   ├── ocr_engine.py                # Tesseract OCR text extraction
│   ├── object_detection.py          # YOLOv8 nano object detection
│   └── vision_analyzer.py           # OCR → LLM interpretation pipeline
│
├── hik_automation/                  # Desktop automation & browser control
│   ├── __init__.py
│   ├── desktop_control.py           # AppleScript/PyAutoGUI desktop automation
│   ├── browser_automation.py        # Playwright headless browser (DuckDuckGo)
│   └── workflows.py                 # Pre-built automation workflows
│
├── hik_gui/                         # Electron desktop GUI
│   ├── main.js                      # Electron main process
│   ├── preload.js                   # Context bridge (IPC ↔ WebSocket)
│   ├── renderer.js                  # Frontend logic & state machine
│   ├── index.html                   # HTML structure
│   ├── styles.css                   # Glassmorphism dark theme (~10KB)
│   ├── package.json                 # Electron dependencies
│   └── node_modules/                # npm packages
│
├── data/                            # Runtime data (auto-created)
│   ├── hik_memory.db                # SQLite database
│   ├── screenshots/                 # Captured screenshots
│   └── vector_store/                # FAISS index + metadata
│       ├── index.faiss
│       └── metadata.json
│
├── logs/                            # Structured logs (auto-created)
├── configs/                         # Config overrides (auto-created, currently empty)
└── venv/                            # Python virtual environment
```

**Total source files**: ~40 files across 8 Python packages + 1 Electron app

---

## 3. System Architecture

### High-Level Architecture

```mermaid
graph TB
    subgraph "User Interface"
        MIC["🎤 Microphone"]
        SPK["🔊 Speaker"]
        GUI["🖥️ Electron GUI"]
    end

    subgraph "Voice Pipeline"
        AR["AudioRouter"]
        WW["WakeWord Detector<br/>(OpenWakeWord/ONNX)"]
        STT["Speech-to-Text<br/>(Faster-Whisper)"]
        TTS["Text-to-Speech<br/>(macOS say)"]
        SB["StreamingBuffer"]
    end

    subgraph "Brain"
        ORC["Orchestrator<br/>(The Brain)"]
        IR["IntentRouter<br/>(Regex Classifier)"]
        RA["ReasoningAgent<br/>(LLM Conversation)"]
        PL["PlannerAgent<br/>(Task Planning)"]
        WE["WorkflowEngine<br/>(Plan Execution)"]
    end

    subgraph "Tools & Actions"
        ST["SystemTools<br/>(Volume/Brightness/Apps)"]
        FT["FileTools<br/>(File CRUD)"]
        SR["SearchTools<br/>(DuckDuckGo)"]
        DC["DesktopControl<br/>(AppleScript/PyAutoGUI)"]
        BA["BrowserAutomation<br/>(Playwright)"]
        VA["VisionAnalyzer<br/>(OCR + YOLO)"]
    end

    subgraph "Memory"
        EM["EpisodicMemory<br/>(SQLite)"]
        SM["SemanticMemory"]
        VS["VectorStore<br/>(FAISS)"]
        MR["MemoryRetrieval"]
        SU["Summarizer"]
    end

    subgraph "Infrastructure"
        EB["EventBus"]
        SM2["StateManager"]
        RM["ResourceManager<br/>(RAM Watchdog)"]
        WS["WebSocketServer"]
        OL["Ollama LLM<br/>(llama3.2:3b)"]
    end

    MIC --> AR
    AR --> WW
    AR --> STT
    TTS --> SPK
    SB --> TTS
    GUI <--> WS

    WW -->|"wake detected"| ORC
    STT -->|"transcribed text"| ORC
    ORC --> IR
    IR -->|"intent"| ORC
    ORC --> RA
    ORC --> PL
    PL --> WE
    RA --> SB
    ORC --> ST
    ORC --> FT
    ORC --> SR
    ORC --> DC
    ORC --> BA
    ORC --> VA
    WE --> ST
    WE --> FT
    WE --> SR

    ORC --> SM
    SM --> EM
    SM --> VS
    MR --> SM
    SU --> EM

    RA <--> OL
    PL <--> OL
    SU <--> OL

    WS --> ORC
    ORC --> SM2
    SM2 --> WS
    RM --> OL
    EB --> ORC
</graph>
```

### Component Dependency Graph

```mermaid
graph LR
    main["main.py"] --> ORC["Orchestrator"]
    ORC --> EB["EventBus"]
    ORC --> SM["StateManager"]
    ORC --> RM["ResourceManager"]
    ORC --> WS["WebSocketServer"]
    ORC --> AR["AudioRouter"]
    ORC --> WW["WakeWordDetector"]
    ORC --> STT["SpeechToText"]
    ORC --> TTS["TextToSpeech"]
    ORC --> SB["StreamingBuffer"]
    ORC --> IR["IntentRouter"]
    ORC --> RA["ReasoningAgent"]
    ORC --> PL["PlannerAgent"]
    ORC --> WE["WorkflowEngine"]
    ORC --> SyT["SystemTools"]
    ORC --> FT["FileTools"]
    ORC --> SeT["SearchTools"]
    ORC --> DC["DesktopControl"]
    ORC --> VA["VisionAnalyzer"]
    ORC --> SEM["SemanticMemory"]
    ORC --> MR["MemoryRetrieval"]

    TTS --> AR
    SB --> TTS
    SEM --> EM["EpisodicMemory"]
    SEM --> VS["VectorStore"]
    MR --> SEM
    VA --> SC["ScreenCapture"]
    VA --> OCR["OCREngine"]
    VA --> OD["ObjectDetector"]
```

---

## 4. Module-by-Module Breakdown

### 4.1 Entry Point — [main.py](file:///Users/ishanhirani/Desktop/HIK/main.py)

| Item | Detail |
|---|---|
| **Purpose** | Bootstrap the application |
| **CLI args** | `--debug` (verbose logging), `--no-voice` (disable voice) |
| **Boot sequence** | Parse args → setup logging → check Python ≥ 3.11 → verify Ollama → `asyncio.run(Orchestrator)` |
| **Ollama check** | Uses `ollama.list()` to verify the configured model is available |
| **Signal handling** | `SIGINT`/`SIGTERM` → graceful `orchestrator.shutdown()` |

---

### 4.2 Core Package — `hik_core/`

#### [config.py](file:///Users/ishanhirani/Desktop/HIK/hik_core/config.py) — Centralized Configuration

All tunable parameters in frozen dataclasses. Single global `config = HIKConfig()` singleton. Auto-creates `logs/`, `configs/`, `data/` directories on import.

> [!NOTE]
> See [Section 10: Configuration Reference](#10-configuration-reference) for every parameter and its default value.

---

#### [orchestrator.py](file:///Users/ishanhirani/Desktop/HIK/hik_core/orchestrator.py) — The Brain (~807 lines)

The central coordinator. Initializes and wires all 20+ subsystems.

**Key Methods:**

| Method | Purpose |
|---|---|
| `start()` | Full boot: banner → init memory → start services → launch GUI → mic → main loop |
| `shutdown()` | Graceful cleanup: cancel timers → stop mic → stop services → persist memory |
| `_main_loop()` | Outer loop: IDLE → drain audio → wake word listen → callback |
| `_on_wake_word_detected()` | Conversation loop: TTS "Yes?" → (record → classify → execute) × N |
| `_execute_intent()` | Routes to handler by IntentType |
| `_handle_system_command()` | Volume, brightness, apps, timers |
| `_handle_conversation()` | Streaming LLM → StreamingBuffer → TTS |
| `_handle_search()` | DuckDuckGo → instant answer or LLM summary |
| `_handle_file_operation()` | Create, delete, find files/folders |
| `_handle_complex_task()` | PlannerAgent → WorkflowEngine → summary |
| `_handle_vision()` | Screenshot, OCR, object detection |
| `_run_timer()` | Background async timer with notification + TTS alert |

**Conversation Loop Detail:**

```
Wake word detected
  └→ TTS "Yes?"
  └→ LOOP (while running):
       ├→ STT record_and_transcribe()
       ├→ If no speech:
       │    ├→ Retry 1: TTS "I'm still here. Go ahead."
       │    └→ Retry 2: TTS "Going to sleep." → break
       ├→ If speech:
       │    ├→ Reset silence counter
       │    ├→ Save to memory
       │    ├→ IntentRouter.classify(text) → Intent
       │    ├→ If "goodbye" → TTS "Goodbye." → shutdown
       │    └→ _execute_intent(intent)
       └→ Increment interaction counter
```

---

#### [event_bus.py](file:///Users/ishanhirani/Desktop/HIK/hik_core/event_bus.py) — Async Pub/Sub

| Method | Purpose |
|---|---|
| `subscribe(event, handler)` | Register async callback for named event |
| `unsubscribe(event, handler)` | Remove handler |
| `emit(event, data)` | Fire event to all subscribers via `asyncio.gather()` |
| `get_history()` | Returns last 100 events |

---

#### [state_manager.py](file:///Users/ishanhirani/Desktop/HIK/hik_core/state_manager.py) — State Machine

**States:**

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> LISTENING: wake word detected
    LISTENING --> THINKING: speech transcribed
    THINKING --> SPEAKING: response generated
    THINKING --> EXECUTING: tool/system command
    SPEAKING --> LISTENING: ready for next command
    EXECUTING --> SPEAKING: result ready
    LISTENING --> IDLE: silence timeout / goodbye
    IDLE --> SHUTTING_DOWN: shutdown signal
    SPEAKING --> SHUTTING_DOWN: goodbye
    ANY --> ERROR: exception
    ERROR --> IDLE: recovery
```

| Method | Purpose |
|---|---|
| `set_state(new_state)` | Transition state, record history, notify listeners |
| `new_session()` | Generate new session ID (`session_<8-hex>`) |
| `increment_interaction()` | Count interactions per session |
| `get_status()` | Returns full snapshot dict |

---

#### [resource_manager.py](file:///Users/ishanhirani/Desktop/HIK/hik_core/resource_manager.py) — RAM Watchdog

**Purpose**: Prevents swap pressure on 8GB M1 by monitoring RAM and unloading idle models.

| Method | Purpose |
|---|---|
| `get_ram_usage_mb()` | macOS: parses `vm_stat` (active + wired + compressed pages × 16KB) |
| `check_and_respond()` | ≥ 7GB: EMERGENCY — unload all Ollama models. ≥ 6GB: warning log |
| `unload_ollama_model(name)` | `ollama.generate(model, prompt="", keep_alive=0)` |
| `prepare_for_heavy_task(type)` | Pre-unloads models before browser automation |
| `start_monitoring()` / `stop_monitoring()` | Background loop every 30 seconds |

---

#### [websocket_server.py](file:///Users/ishanhirani/Desktop/HIK/hik_core/websocket_server.py) — GUI Bridge

Runs on `ws://127.0.0.1:8765`. Bridges Python backend ↔ Electron GUI.

| Method | Purpose |
|---|---|
| `start()` | Launch WebSocket server |
| `on(type, callback)` | Register handler for incoming message type |
| `broadcast(type, data)` | Send JSON to all connected GUI clients |

**Message Types:**

| Direction | Type | Data |
|---|---|---|
| Backend → GUI | `state_change` | `{state: "listening"}` |
| Backend → GUI | `chat` | `{role: "user"/"bot", text: "..."}` |
| Backend → GUI | `status` | `{online_mode, sensitivity, tts_speed}` |
| Backend → GUI | `error` | `{message: "..."}` |
| GUI → Backend | `wake_trigger` | `{}` |
| GUI → Backend | `settings_change` | `{sensitivity, tts_speed, network_mode}` |
| GUI → Backend | `connect` | `{}` |

---

### 4.3 Voice Package — `hik_voice/`

#### [audio_router.py](file:///Users/ishanhirani/Desktop/HIK/hik_voice/audio_router.py) — Microphone Manager

**Responsibilities**: Mic stream management, echo prevention, continuous noise floor tracking.

| Component | Detail |
|---|---|
| **Stream** | `sounddevice.InputStream` — 16kHz, mono, int16, 1280 samples/chunk (80ms) |
| **Queue** | `asyncio.Queue(maxsize=100)` — bounded, drops on overflow |
| **Thread bridge** | `loop.call_soon_threadsafe()` from C audio thread → asyncio |

**Echo Prevention Flow:**

```
TTS starts → lock_mic() → audio callback DROPS all chunks → queue stops filling
TTS ends   → unlock_mic() → drain_queue() flushes stale data → fresh audio flows
```

**Noise Floor Algorithm (Asymmetric EMA):**

```python
# First 10 chunks: Running average (calibration)
# After calibration:
if energy < noise_floor:
    noise_floor = 0.9 * noise_floor + 0.1 * energy    # Fast DOWN (ambient got quieter)
else:
    noise_floor = 0.999 * noise_floor + 0.001 * energy # Slow UP (resist speech spikes)
```

> [!TIP]
> The asymmetric tracking ensures speech doesn't inflate the baseline, while the floor drops quickly when the environment gets quieter (e.g., fan turns off).

---

#### [wakeword.py](file:///Users/ishanhirani/Desktop/HIK/hik_voice/wakeword.py) — Wake Word Detection

| Item | Detail |
|---|---|
| **Model** | `hey_jarvis_v0.1.onnx` (~1.2MB), bundled in `openwakeword` package |
| **Framework** | ONNX Runtime |
| **Threshold** | 0.35 confidence |
| **Latency** | ~1ms per prediction (inline, no thread dispatch) |
| **Loading** | 100% offline — resolves absolute path to bundled model file |

**Detection Loop:**
1. Load model + reset internal state (clears previous session residuals)
2. For each 80ms audio chunk:
   - Convert to int16 mono if needed
   - `model.predict(chunk)` — returns `{"hey_jarvis_v0.1": 0.0-1.0}`
   - If score ≥ 0.35 → DETECTED → reset model → fire callback

---

#### [stt.py](file:///Users/ishanhirani/Desktop/HIK/hik_voice/stt.py) — Speech-to-Text

| Item | Detail |
|---|---|
| **Engine** | Faster-Whisper (CTranslate2 backend) |
| **Model** | `base.en` (~150MB RAM), quantized int8 |
| **Decoding** | Greedy (beam_size=1) for speed |
| **VAD** | Two-layer: energy-based + Whisper's built-in filter |

**Two-Phase Recording:**

```mermaid
sequenceDiagram
    participant User
    participant STT
    participant Whisper

    Note over STT: Phase 1: Grace Period (up to 8 seconds)
    STT->>STT: Wait for speech energy above threshold
    alt No speech in 8 seconds
        STT-->>User: return None (go to sleep)
    else Speech detected!
        Note over STT: Phase 2: Record until silence
        STT->>STT: Record until 500ms sustained silence
        STT->>Whisper: Send audio buffer (in thread)
        Whisper-->>STT: Transcribed text
        STT-->>User: return text
    end
```

**VAD Threshold Calculation:**

```python
silence_threshold = max(350.0, min(1200.0, noise_floor × 1.6))
# Clamped between 350-1200
# noise_floor comes from AudioRouter's continuous calibration
```

---

#### [tts.py](file:///Users/ishanhirani/Desktop/HIK/hik_voice/tts.py) — Text-to-Speech

| Item | Detail |
|---|---|
| **macOS** | Native `say -v Samantha -r 200 <text>` (zero RAM cost) |
| **Windows** | PowerShell `System.Speech.Synthesis.SpeechSynthesizer` |
| **Rate** | 200 WPM default, adjustable via GUI (0.5x–2.0x) |
| **Cleanup** | Removes markdown `*_`#[]()`, URLs, extra spaces before speaking |
| **Barge-in** | `stop()` terminates speech subprocess immediately |

---

#### [streaming_buffer.py](file:///Users/ishanhirani/Desktop/HIK/hik_voice/streaming_buffer.py) — Real-Time Streaming TTS

**Purpose**: Makes HIK feel "alive" — starts speaking before the full LLM response is generated.

**Algorithm:**
1. Tokens from LLM stream are fed into a buffer
2. When buffer ≥ 20 chars AND a sentence boundary (`.!?`) is found → queue for TTS
3. For buffers > 100 chars, also split on clause boundaries (`,;:`)
4. Background `_speaker_loop` consumes the queue and calls `tts.speak()` sequentially
5. `flush()` sends remaining text and waits for speaker to finish

---

### 4.4 Agents Package — `hik_agents/`

#### [intent_router.py](file:///Users/ishanhirani/Desktop/HIK/hik_agents/intent_router.py) — Intent Classification

> [!IMPORTANT]
> See [Section 6: Intent Classification System](#6-intent-classification-system) for the complete list of all 30+ regex patterns.

**Classification Priority Order:**
1. Complex task indicators (score ≥ 2) → `COMPLEX_TASK`
2. System command patterns → `SYSTEM_COMMAND`
3. Goodbye patterns → `SYSTEM_COMMAND` (goodbye)
4. Search patterns → `SEARCH`
5. File operation patterns → `FILE_OPERATION`
6. Vision patterns → `VISION`
7. **Fallback** → `CONVERSATION` (sent to LLM)

---

#### [reasoning_agent.py](file:///Users/ishanhirani/Desktop/HIK/hik_agents/reasoning_agent.py) — LLM Conversation

| Item | Detail |
|---|---|
| **Model** | `config.llm.primary_model` (llama3.2:3b) |
| **Streaming** | Token-by-token via `ollama.chat(stream=True)` |
| **Context** | Last 6 messages, trimmed when > 12 |
| **Temperature** | 0.7 |
| **Max tokens** | 512 |

---

#### [planner.py](file:///Users/ishanhirani/Desktop/HIK/hik_agents/planner.py) — Task Planner

Breaks complex tasks into executable step-by-step plans using the LLM.

| Item | Detail |
|---|---|
| **Temperature** | 0.2 (deterministic) |
| **Output** | JSON array of steps: `[{step, tool, input, depends_on}]` |
| **Available tools** | `search_web`, `find_files`, `open_app`, `create_file`, `create_directory`, `reasoning` |

---

#### [workflow_engine.py](file:///Users/ishanhirani/Desktop/HIK/hik_agents/workflow_engine.py) — Plan Executor

Executes plans generated by PlannerAgent:
- Routes each step to the appropriate tool by `step.tool`
- **Chains outputs**: dependent steps get previous step's output as context
- **Reasoning steps**: use a separate `ollama.chat()` call with concise system prompt
- **Continues on failure**: doesn't abort the whole plan if one step fails

---

### 4.5 Tools Package — `hik_tools/`

#### [system_tools.py](file:///Users/ishanhirani/Desktop/HIK/hik_tools/system_tools.py) — OS Control

| Function | macOS Implementation |
|---|---|
| `open_app(name)` | `open -a "AppName"` (with alias resolution) |
| `close_app(name)` | AppleScript: `tell application "X" to quit` |
| `set_volume(level)` | AppleScript: `set volume output volume N` |
| `get_volume()` | AppleScript: `output volume of (get volume settings)` |
| `change_volume(dir)` | Get current ± 10 |
| `mute()` / `unmute()` | AppleScript: `set volume with/without output muted` |
| `set_brightness(level)` | **Primary**: ctypes → `DisplayServices` private framework. **Fallback**: AppleScript key codes |
| `get_brightness()` | ctypes → `DisplayServicesGetBrightness` |
| `send_notification(title, msg)` | AppleScript: `display notification` |
| `get_battery()` | `pmset -g batt` |

**App Aliases** (17 entries):
`chrome` → Google Chrome, `safari` → Safari, `firefox` → Firefox, `slack` → Slack, `spotify` → Spotify, `terminal` → Terminal, `iterm` → iTerm, `finder` → Finder, `calculator` → Calculator, `calendar` → Calendar, `notes` → Notes, `settings` → System Settings, `vscode` → Visual Studio Code, `zoom` → zoom.us, etc.

**Brightness Implementation (ctypes)**:
```python
# Uses macOS private framework — no permissions needed
lib = ctypes.cdll.LoadLibrary(
    "/System/Library/PrivateFrameworks/DisplayServices.framework/DisplayServices"
)
lib.DisplayServicesSetBrightness(display_id, ctypes.c_float(level / 100.0))
```

---

#### [file_tools.py](file:///Users/ishanhirani/Desktop/HIK/hik_tools/file_tools.py) — File Operations

| Function | Purpose | Safety |
|---|---|---|
| `create_file(path, content)` | Create new file | Checks `_ALLOWED_ROOTS`, refuses if exists |
| `create_directory(path)` | Create directory (with parents) | Checks `_ALLOWED_ROOTS` |
| `delete_file(path, confirmed)` | Delete file/directory | Requires `confirmed=True` |
| `find_files(dir, pattern)` | Recursive glob search | Max 50 results |
| `read_file(path)` | Read text file | Max 5000 chars |
| `list_directory(path)` | List dir contents | Shows name, type, size |
| `file_info(path)` | File metadata | Name, type, size, extension |

**Safety**: `_ALLOWED_ROOTS` = `[home, ~/Desktop, ~/Documents, ~/Downloads]`

---

#### [search_tools.py](file:///Users/ishanhirani/Desktop/HIK/hik_tools/search_tools.py) — Web Search

| Function | Purpose |
|---|---|
| `quick_search(query)` | HTTP GET to DuckDuckGo API → instant answers + related topics |
| `format_results_for_llm(results)` | Formats results as numbered list for LLM context |

---

### 4.6 Memory Package — `hik_memory/`

> [!IMPORTANT]
> See [Section 7: Database Design](#7-database-design) for complete schema details.

**Three-Layer Memory Architecture:**

```mermaid
graph TB
    subgraph "Layer 3: Retrieval"
        MR["MemoryRetrieval<br/>Builds enriched LLM prompts"]
    end
    subgraph "Layer 2: Semantic"
        SM["SemanticMemory<br/>Coordinates storage + search"]
    end
    subgraph "Layer 1: Storage"
        EM["EpisodicMemory<br/>(SQLite)"]
        VS["VectorStore<br/>(FAISS + all-MiniLM-L6-v2)"]
    end
    subgraph "Utilities"
        SU["Summarizer<br/>LLM-powered compression"]
    end

    MR --> SM
    SM --> EM
    SM --> VS
    SU --> EM
    MR -->|"preferences + vectors + recent turns"| LLM["LLM Context"]
```

---

### 4.7 Vision Package — `hik_vision/`

| Module | Purpose | Implementation |
|---|---|---|
| [screen_capture.py](file:///Users/ishanhirani/Desktop/HIK/hik_vision/screen_capture.py) | Screenshot capture | macOS: `screencapture -x`, saves to `data/screenshots/` |
| [ocr_engine.py](file:///Users/ishanhirani/Desktop/HIK/hik_vision/ocr_engine.py) | Text extraction from images | Tesseract OCR via `pytesseract` + `Pillow` |
| [object_detection.py](file:///Users/ishanhirani/Desktop/HIK/hik_vision/object_detection.py) | Object detection | YOLOv8 nano (~6MB, ~50MB RAM) |
| [vision_analyzer.py](file:///Users/ishanhirani/Desktop/HIK/hik_vision/vision_analyzer.py) | Screen → LLM interpretation | Capture → OCR → LLM summary (temp=0.3) |

---

### 4.8 Automation Package — `hik_automation/`

#### [desktop_control.py](file:///Users/ishanhirani/Desktop/HIK/hik_automation/desktop_control.py) — Desktop Automation

| Function | macOS Implementation |
|---|---|
| `get_active_window()` | AppleScript: `System Events → frontmost app name` |
| `list_running_apps()` | AppleScript: `every non-background app` |
| `activate_app(name)` | AppleScript: `tell app to activate` |
| `lock_screen()` | `pmset displaysleepnow` |
| `get_clipboard()` | `pbpaste` |
| `set_clipboard(text)` | `pbcopy` via stdin |
| `type_text(text)` | PyAutoGUI: `typewrite(text, interval=0.02)` |
| `hotkey(*keys)` | PyAutoGUI: `hotkey(*keys)` |

#### [browser_automation.py](file:///Users/ishanhirani/Desktop/HIK/hik_automation/browser_automation.py) — Headless Browser

| Item | Detail |
|---|---|
| **Engine** | Playwright (Chromium, headless) |
| **RAM** | ~500MB–1GB when active |
| **Pre-launch** | ResourceManager unloads Ollama models first |
| **Search** | `html.duckduckgo.com/html/?q=...` |
| **Flags** | `--no-sandbox`, `--single-process`, `--disable-gpu` |

---

## 5. Voice Pipeline — Detailed Flow

### Complete Audio Flow (Boot to Response)

```mermaid
sequenceDiagram
    participant Mic as 🎤 Microphone
    participant AR as AudioRouter
    participant WW as WakeWord
    participant ORC as Orchestrator
    participant STT as SpeechToText
    participant IR as IntentRouter
    participant LLM as Ollama LLM
    participant SB as StreamingBuffer
    participant TTS as TextToSpeech
    participant SPK as 🔊 Speaker

    Note over AR: Boot: start_mic_stream()
    Mic->>AR: 80ms audio chunks (1280 samples @ 16kHz)
    AR->>AR: Track noise floor (asymmetric EMA)
    AR->>WW: Yield chunks via audio_stream()

    loop Every 80ms
        WW->>WW: model.predict(chunk) — ~1ms inline
    end

    Note over WW: score ≥ 0.35!
    WW->>ORC: on_detected({confidence: 0.93})
    ORC->>WW: stop()
    ORC->>TTS: speak("Yes?")
    TTS->>AR: lock_mic()
    TTS->>SPK: macOS say "Yes?"
    TTS->>AR: unlock_mic() + drain_queue()

    Note over ORC: Conversation Loop
    ORC->>STT: record_and_transcribe()
    Note over STT: Phase 1: Grace period (8s max)
    Mic->>AR: audio chunks
    AR->>STT: chunks via audio_stream()
    Note over STT: Phase 2: Record until 500ms silence
    STT->>STT: Whisper transcribe (in thread)
    STT->>ORC: "set brightness to 80"

    ORC->>IR: classify("set brightness to 80")
    IR->>ORC: Intent(SYSTEM_COMMAND, set_brightness, "80")

    ORC->>ORC: SystemTools.set_brightness(80)
    ORC->>TTS: speak("Brightness set to 80%")
    TTS->>AR: lock_mic()
    TTS->>SPK: macOS say
    TTS->>AR: unlock_mic() + drain_queue()

    Note over ORC: Loop back to listening...
```

### Echo Prevention Detail

```
Timeline:
─────────────────────────────────────────────────────────────
│ TTS SPEAKING              │ LISTENING FOR NEXT COMMAND    │
│ mic LOCKED (drops audio)  │ mic UNLOCKED (fresh audio)    │
│ queue NOT filling          │ queue DRAINED then filling    │
─────────────────────────────────────────────────────────────
                            ^
                            └── drain_queue() here flushes
                                any residual TTS echo audio
```

---

## 6. Intent Classification System

### All Regex Patterns (Complete Reference)

#### System Command Patterns (16 patterns → 10 actions)

| # | Pattern | Action | Example Match |
|---|---|---|---|
| 1 | `\b(?:set\|start)?\s*(?:a\s+)?timer\s+(?:for\s+\|of\s+)?(\d+\s*(?:second\|sec\|minute\|min\|hour\|hr\|s\|m\|h)s?)` | `set_timer` | "set a timer for 5 minutes" |
| 2 | `\b(?:set\|start)?\s*(?:a\s+)?(\d+\s*(?:second\|sec\|minute\|min\|hour\|hr\|s\|m\|h)s?)\s+timer\b` | `set_timer` | "start a 5 minute timer" |
| 3 | `\b(?:stop\|cancel\|clear\|remove)\s+(?:the\s+\|my\s+)?timer\b` | `cancel_timer` | "cancel my timer" |
| 4 | `\btimer\s+(?:stop\|cancel\|clear\|off)\b` | `cancel_timer` | "timer off" |
| 5 | `\b(?:open\|launch\|start\|run)\s+(.+)` | `open_app` | "open Safari" |
| 6 | `\b(?:close\|quit\|exit\|kill)\s+(.+)` | `close_app` | "close Spotify" |
| 7 | `\b(?:set\s+)?(?:volume\|sound)\s+(?:set\s+to\s+\|to\s+)?(\d+)` | `set_volume` | "volume to 60" |
| 8 | `\b(?:increase\|decrease\|raise\|lower\|turn up\|turn down\|up\|down)\s+(?:the\s+)?(?:volume\|sound)\b` | `change_volume` | "turn up the volume" |
| 9 | `\b(?:volume\|sound)\s+(?:up\|down\|...)\b` | `change_volume` | "volume up" |
| 10 | `\b(?:louder\|quieter\|softer)\b` | `change_volume` | "louder" |
| 11 | `\bmute\b` | `mute` | "mute" |
| 12 | `\bunmute\b` | `unmute` | "unmute" |
| 13 | `\b(?:set\s+)?brightness\s+(?:set\s+to\s+\|to\s+)?(\d+)` | `set_brightness` | "brightness 80" |
| 14 | `\b(?:increase\|...\|dim)\s+(?:the\s+)?(?:brightness\|screen)\b` | `change_brightness` | "dim the screen" |
| 15 | `\b(?:brightness\|screen)\s+(?:up\|down\|...)\b` | `change_brightness` | "brightness up" |
| 16 | `\b(?:brighter\|dimmer)\b` | `change_brightness` | "dimmer" |

#### Search Patterns (3 patterns → 2 actions)

| # | Pattern | Action | Example |
|---|---|---|---|
| 1 | `\b(?:search\|google\|look up)\s+(?:for\s+)?(.+)` | `web_search` | "search for Python tutorials" |
| 2 | `\bfind\s+(?:for\s+)?(?!file\|folder\|directory)(.+)` | `web_search` | "find latest news on AI" |
| 3 | `\bwhat(?:'s\| is) the (?:latest\|recent\|current)\s+(.+)` | `web_search` | "what's the latest on SpaceX" |

#### File Patterns (4 patterns → 4 actions)

| # | Pattern | Action | Example |
|---|---|---|---|
| 1 | `\b(?:create\|make\|new)\s+...(?:folder\|directory)\s+(.+)` | `create_directory` | "create a folder named projects" |
| 2 | `\b(?:create\|make\|new)\s+...file\s+(.+)` | `create_file` | "create a file notes.txt" |
| 3 | `\b(?:delete\|remove)\s+...(?:file\|folder)\s+(.+)` | `delete` | "delete the folder temp" |
| 4 | `\b(?:find\|locate\|where is)\s+...(.+)` | `find` | "find my resume file" |

#### Goodbye Patterns (1 pattern)

```regex
\b(?:bye|goodbye?|see you|good night|that's all|stop(?!\s+(?:the\s+)?timer\b)|shut down)\b
```

> [!NOTE]
> "stop" has a **negative lookahead** `(?!\s+(?:the\s+)?timer\b)` so that "stop the timer" is NOT matched as goodbye.

#### Vision Patterns (7 patterns → 4 actions)

| Pattern | Action |
|---|---|
| `what's on my screen` | `read_screen` |
| `read my screen` | `read_screen` |
| `take a screenshot` | `screenshot` |
| `what do you see` | `read_screen` |
| `what app is running` | `read_screen` |
| `ocr` | `ocr` |
| `detect objects` | `detect_objects` |

#### Complexity Indicators (6 patterns)

Used to detect multi-step tasks that need the PlannerAgent:
- Chaining words: `and then`, `after that`, `also`, `next`
- Deep reasoning: `research`, `investigate`, `analyze`, `compare`
- Summarization: `summarize`, `write a report`
- Search + action: `find...save/create/send`
- Scrape + process: `download...from/and`
- Explicit: `step by step`, `plan`, `workflow`, `automate`

---

## 7. Database Design

### SQLite Database — `data/hik_memory.db`

#### Table: `conversations` — Episodic Memory

```sql
CREATE TABLE conversations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    role        TEXT NOT NULL,          -- 'user' or 'assistant'
    content     TEXT NOT NULL,
    intent_type TEXT,                   -- e.g., 'system_command', 'conversation'
    timestamp   TEXT NOT NULL           -- ISO 8601 UTC
);

CREATE INDEX idx_conv_session   ON conversations(session_id);
CREATE INDEX idx_conv_timestamp ON conversations(timestamp);
```

#### Table: `preferences` — User Knowledge

```sql
CREATE TABLE preferences (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL           -- ISO 8601 UTC
);
```

#### Table: `tasks` — Task History

```sql
CREATE TABLE tasks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    description  TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'pending',  -- 'pending', 'completed'
    result       TEXT,
    created_at   TEXT NOT NULL,
    completed_at TEXT
);

CREATE INDEX idx_tasks_status ON tasks(status);
```

#### Table: `summaries` — Compressed Episodic Memory

```sql
CREATE TABLE summaries (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    summary    TEXT NOT NULL,
    turn_count INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
```

### ER Diagram

```mermaid
erDiagram
    CONVERSATIONS {
        int id PK
        text session_id
        text role
        text content
        text intent_type
        text timestamp
    }

    PREFERENCES {
        text key PK
        text value
        text updated_at
    }

    TASKS {
        int id PK
        text description
        text status
        text result
        text created_at
        text completed_at
    }

    SUMMARIES {
        int id PK
        text session_id
        text summary
        int turn_count
        text created_at
    }

    CONVERSATIONS ||--o{ SUMMARIES : "summarized into"
```

### FAISS Vector Store — `data/vector_store/`

| File | Purpose |
|---|---|
| `index.faiss` | FAISS `IndexFlatIP` (Inner Product for cosine similarity) |
| `metadata.json` | Parallel JSON array: `{text, category, timestamp}` per vector |

| Item | Detail |
|---|---|
| **Embedding model** | `all-MiniLM-L6-v2` (384 dimensions, ~90MB RAM) |
| **Similarity** | Cosine similarity (vectors are L2-normalized before indexing) |
| **Threshold** | Score > 0.3 for relevant memories |
| **Lazy loading** | Model loaded on first use, can be unloaded to free RAM |

### Memory Flow

```mermaid
graph LR
    A["User says something"] --> B["Save to SQLite<br/>(conversations table)"]
    A --> C["Embed with MiniLM-L6-v2"]
    C --> D["Store in FAISS index"]

    E["Next conversation"] --> F["MemoryRetrieval"]
    F --> G["Load user preferences<br/>(preferences table)"]
    F --> H["Vector search FAISS<br/>(score > 0.3)"]
    F --> I["Recent turns<br/>(conversations table)"]
    G --> J["Enriched LLM system prompt"]
    H --> J
    I --> J

    K["10+ turns in session"] --> L["Summarizer"]
    L --> M["LLM summarizes → 2-3 sentences"]
    M --> N["Store in summaries table"]
```

---

## 8. LLM Integration

### Ollama Configuration

| Parameter | Value | Purpose |
|---|---|---|
| `primary_model` | `llama3.2:3b` | Main conversational brain (~2GB RAM) |
| `fallback_model` | `llama3.2:1b` | Ultra-light fallback |
| `advanced_model` | `llama3:8b` | Heavy reasoning (on demand) |
| `host` | `http://localhost:11434` | Ollama API endpoint |
| `keep_alive` | `5m` | Auto-unload after 5 min idle |
| `temperature` | `0.7` | Response creativity |
| `max_tokens` | `512` | Keep responses concise for voice |

### System Prompt

```
You are HIK, a helpful and concise AI assistant.
You speak in short, natural sentences suitable for voice output.
Be direct, accurate, and conversational.
Avoid long lists or markdown formatting — this is a spoken conversation.
```

### LLM Interaction Flow

```mermaid
sequenceDiagram
    participant ORC as Orchestrator
    participant MR as MemoryRetrieval
    participant RA as ReasoningAgent
    participant OL as Ollama
    participant SB as StreamingBuffer
    participant TTS as TTS

    ORC->>MR: Build enriched context
    MR->>MR: Load preferences + vector memories + recent turns
    MR-->>ORC: Enriched system prompt

    ORC->>RA: think(user_text)
    RA->>OL: ollama.chat(stream=True)

    loop Token by token
        OL-->>RA: token
        RA-->>ORC: yield token
        ORC->>SB: feed(token)
        Note over SB: Buffer until sentence boundary
        SB->>TTS: speak(complete sentence)
        TTS->>TTS: macOS `say` subprocess
    end

    ORC->>SB: flush()
    SB->>TTS: speak(remaining text)
    ORC->>ORC: Save response to memory
```

### Context Management

| Layer | Source | Limit |
|---|---|---|
| System prompt | Config + enriched preferences | 1 message |
| Semantic memories | FAISS vector search (score > 0.3) | Injected into system prompt |
| Conversation context | ReasoningAgent internal | Last 6 messages (trimmed at 12) |
| Episodic history | SQLite conversations table | Last 10 per session |

---

## 9. GUI (Electron) Architecture

### Window Properties

| Property | Value |
|---|---|
| **Size** | 400 × 600px |
| **Style** | Transparent, frameless, always-on-top |
| **Theme** | Dark glassmorphism with `backdrop-filter: blur()` |
| **Font** | Inter (Google Fonts) |
| **Tray icon** | Programmatic 16×16 blue circle (RGB: 99, 102, 241) |
| **Global shortcut** | `Cmd+Shift+Space` (macOS) / `Ctrl+Shift+Space` (Windows) |

### State Machine — Orb Colors & Animations

| State | Orb Color | Animation |
|---|---|---|
| `sleeping` | Dim blue (#3b3f8a → #1e1e3f) | 3s pulse |
| `wake-detected` | Bright indigo (#818cf8 → #6366f1) | 0.4s flash + glow burst |
| `listening` | Blue (#818cf8 → #4f46e5) | 1.5s breathing + waveform canvas |
| `processing` | Conic gradient (indigo→purple→pink) | 1.5s spin |
| `speaking` | Green (#4ade80 → #22c55e) | 0.8s pulse |
| `error` | Red (#f87171 → #ef4444) | 0.5s shake |
| `follow-up` | Purple (#c084fc → #a855f7) | 1.2s pulse |

### Communication (IPC Bridge)

```mermaid
graph LR
    subgraph "Electron Main Process"
        M["main.js"]
        WS_C["WebSocket Client"]
    end

    subgraph "Electron Renderer"
        R["renderer.js"]
        P["preload.js<br/>(window.hik API)"]
    end

    subgraph "Python Backend"
        WS_S["WebSocketServer<br/>:8765"]
        ORC["Orchestrator"]
    end

    R <-->|"IPC"| P
    P <-->|"IPC"| M
    M <-->|"WebSocket"| WS_C
    WS_C <-->|"ws://127.0.0.1:8765"| WS_S
    WS_S <-->|"events"| ORC
```

### UI Components

- **Connection badge**: Top-right — Disconnected (red) / Online (green) / Offline (blue)
- **Orb**: 120px circle, clickable to wake from sleeping/follow-up states
- **Text pill**: Shows user input (🎤) + response (💬), auto-hides after 8s
- **Chat history**: Scrollable, max 20 messages, glassmorphism background
- **Settings panel**: Slide-up — Wake Sensitivity (0–1), TTS Speed (0.5x–2.0x), Network Mode (Auto/Online/Offline)
- **Waveform visualizer**: Canvas-based, 64-point circular waveform (active during LISTENING)

---

## 10. Configuration Reference

### All Parameters with Defaults

| Category | Parameter | Default | Description |
|---|---|---|---|
| **LLM** | `primary_model` | `llama3.2:3b` | Fast conversational model |
| | `fallback_model` | `llama3.2:1b` | Ultra-light fallback |
| | `advanced_model` | `llama3:8b` | Heavy reasoning (on demand) |
| | `ollama_host` | `http://localhost:11434` | Ollama API endpoint |
| | `keep_alive` | `5m` | Auto-unload after idle |
| | `temperature` | `0.7` | LLM creativity |
| | `max_tokens` | `512` | Max response length |
| **STT** | `model_size` | `base.en` | Whisper model (~150MB) |
| | `device` | `cpu` | Inference device |
| | `compute_type` | `int8` | Quantization level |
| | `beam_size` | `1` | Greedy decoding (fastest) |
| | `language` | `en` | Recognition language |
| | `vad_filter` | `True` | Whisper's built-in VAD |
| | `vad_min_silence_duration_ms` | `500` | Silence to end recording |
| **TTS** | `macos_voice` | `Samantha` | macOS voice name |
| | `macos_rate` | `200` | Words per minute |
| | `piper_model` | `en_US-lessac-medium` | Windows fallback (future) |
| **Wake Word** | `model_name` | `hey_jarvis` | Wake word model name |
| | `threshold` | `0.35` | Detection confidence |
| | `inference_framework` | `onnx` | ONNX Runtime |
| **Audio** | `sample_rate` | `16000` | Standard for speech |
| | `channels` | `1` | Mono |
| | `chunk_duration_ms` | `80` | ~80ms chunks |
| | `dtype` | `int16` | Audio sample type |
| | `max_recording_seconds` | `30` | Safety cap |
| **Resource** | `ram_warning_threshold_mb` | `6000` | Warning at 6GB |
| | `ram_critical_threshold_mb` | `7000` | Emergency at 7GB |
| | `model_idle_timeout_seconds` | `300` | Unload after 5 min |
| | `check_interval_seconds` | `30` | Monitor frequency |

---

## 11. RAM Budget & Resource Management

### Memory Budget (8GB M1 MacBook Air)

| Component | RAM Usage | Notes |
|---|---|---|
| macOS System | ~2.5 GB | Base OS overhead |
| Ollama (llama3.2:3b Q4) | ~2.0 GB | Quantized 3B model |
| Faster-Whisper (base.en int8) | ~150 MB | Quantized, lazy-loaded |
| OpenWakeWord (ONNX) | ~10 MB | Tiny ONNX model |
| Python + HIK code | ~100 MB | Interpreter + libraries |
| FAISS + MiniLM-L6-v2 | ~90 MB | Embedding model (lazy) |
| **Total** | **~4.8 GB** | **~3.2 GB headroom** |

### Resource Management Strategy

```mermaid
graph TD
    A["RAM Monitor<br/>(every 30s)"] --> B{"RAM Usage?"}
    B -->|"< 6 GB"| C["✅ Normal operation"]
    B -->|"6-7 GB"| D["⚠️ Warning logged"]
    B -->|"> 7 GB"| E["🚨 EMERGENCY"]
    E --> F["Unload ALL Ollama models<br/>(keep_alive=0)"]
    E --> G["Unload Whisper model"]
    E --> H["Unload embedding model"]

    I["Heavy Task Request<br/>(browser automation)"] --> J["Pre-unload Ollama models"]
    J --> K["Launch Playwright/Chromium<br/>(~500MB-1GB)"]
    K --> L["Task complete → models reload on demand"]
```

---

## 12. Execution Lifecycle

### Complete Boot-to-Shutdown Flow

```mermaid
graph TD
    A["python main.py"] --> B["Parse CLI args<br/>(--debug, --no-voice)"]
    B --> C["Setup structured logging"]
    C --> D["Check Python ≥ 3.11"]
    D --> E["Verify Ollama + model available"]
    E --> F["Orchestrator.__init__()<br/>Wire 20+ subsystems"]
    F --> G["Orchestrator.start()"]

    G --> G1["Print ASCII banner"]
    G1 --> G2["Init SemanticMemory<br/>(best-effort)"]
    G2 --> G3["Start ResourceManager<br/>(every 30s)"]
    G3 --> G4["Start WebSocketServer<br/>(:8765)"]
    G4 --> G5["Launch Electron GUI<br/>(npm start)"]
    G5 --> G6["Start mic stream<br/>(sounddevice)"]
    G6 --> G7["TTS: 'HIK online'"]
    G7 --> G8["Set state: IDLE"]
    G8 --> G9["Start periodic network check<br/>(every 15s)"]
    G9 --> H["_main_loop()"]

    H --> I["Drain stale audio"]
    I --> J["WakeWord.listen()"]
    J --> K{"Wake word detected?"}
    K -->|"Yes (≥0.35)"| L["_on_wake_word_detected()"]
    K -->|"No"| J

    L --> M["TTS: 'Yes?'"]
    M --> N["Conversation Loop"]
    N --> O["STT: record_and_transcribe()"]
    O --> P{"Got speech?"}
    P -->|"No"| Q{"Retry?"}
    Q -->|"1st silence"| R["TTS: 'I'm still here'"]
    R --> O
    Q -->|"2nd silence"| S["TTS: 'Going to sleep'"]
    S --> I
    P -->|"Yes"| T["IntentRouter.classify()"]
    T --> U{"Intent type?"}
    U -->|"Goodbye"| V["TTS: 'Goodbye'"]
    V --> W["shutdown()"]
    U -->|"System"| X["Execute tool"]
    U -->|"Conversation"| Y["Stream LLM → TTS"]
    U -->|"Search"| Z["DuckDuckGo → LLM → TTS"]
    U -->|"File"| AA["File operation"]
    U -->|"Complex"| AB["Planner → Workflow"]
    U -->|"Vision"| AC["Screenshot → OCR → LLM"]
    X --> N
    Y --> N
    Z --> N
    AA --> N
    AB --> N
    AC --> N

    W --> W1["Cancel all timers"]
    W1 --> W2["Stop wake word + mic"]
    W2 --> W3["Stop ResourceManager"]
    W3 --> W4["Stop WebSocket"]
    W4 --> W5["Terminate GUI process"]
    W5 --> W6["Persist memory"]
    W6 --> W7["'👋 HIK terminated.'"]
```

---

## 13. Technology Stack

### Python Dependencies

| Category | Package | Version | Purpose |
|---|---|---|---|
| **Voice** | `sounddevice` | ≥ 0.4.6 | Microphone capture |
| | `numpy` | ≥ 1.24.0 | Audio array processing |
| | `openwakeword` | ≥ 0.6.0 | Wake word detection |
| | `faster-whisper` | ≥ 1.0.0 | Speech-to-text |
| | `onnxruntime` | — | ONNX model inference |
| **LLM** | `ollama` | ≥ 0.3.0 | Local LLM API |
| **Memory** | `faiss-cpu` | ≥ 1.7.4 | Vector similarity search |
| | `sentence-transformers` | ≥ 2.2.2 | Text embeddings |
| **Automation** | `pyautogui` | ≥ 0.9.54 | Desktop control |
| **Vision** | `Pillow` | — | Image processing |
| | `pytesseract` | — | OCR text extraction |
| **Web** | `websockets` | ≥ 11.0.3 | GUI communication |
| | `aiohttp` | — | HTTP client |
| **Utilities** | `structlog` | ≥ 23.1.0 | Structured logging |
| | `pydantic` | ≥ 2.0.0 | Data validation |
| | `psutil` | — | System monitoring |

### External Dependencies

| Dependency | Purpose | Installation |
|---|---|---|
| **Ollama** | Local LLM server | `brew install ollama` |
| **llama3.2:3b** | Conversational AI model | `ollama pull llama3.2:3b` |
| **Tesseract** | OCR engine | `brew install tesseract` |
| **Node.js** | Electron GUI runtime | `brew install node` |
| **Electron** | Desktop GUI framework | `npm install` in `hik_gui/` |

### Runtime Requirements

| Requirement | Minimum |
|---|---|
| **Python** | 3.11+ |
| **OS** | macOS (Apple Silicon) or Windows |
| **RAM** | 8 GB (optimized for M1 Air) |
| **Storage** | ~5 GB (models + dependencies) |
| **Microphone** | Required for voice interaction |
| **Internet** | Optional (all core features work offline) |
