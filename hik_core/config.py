"""
HIK AI — Centralized Configuration

All tunable parameters live here. No magic numbers in source files.
"""

import platform
from pathlib import Path
from dataclasses import dataclass, field


# ─── Paths ───────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = PROJECT_ROOT / "logs"
CONFIGS_DIR = PROJECT_ROOT / "configs"
DATA_DIR = PROJECT_ROOT / "data"

# Ensure directories exist
for _dir in (LOGS_DIR, CONFIGS_DIR, DATA_DIR):
    _dir.mkdir(parents=True, exist_ok=True)


# ─── Platform Detection ─────────────────────────────────────────────────────
IS_MACOS = platform.system() == "Darwin"
IS_WINDOWS = platform.system() == "Windows"


# ─── LLM Configuration ──────────────────────────────────────────────────────
@dataclass(frozen=True)
class LLMConfig:
    """Ollama model configuration."""
    primary_model: str = "llama3.2:3b"           # Fast, low-RAM conversational brain
    fallback_model: str = "llama3.2:1b"          # Ultra-light fallback
    advanced_model: str = "llama3:8b"            # Heavy reasoning (loaded on demand)
    ollama_host: str = "http://localhost:11434"
    keep_alive: str = "5m"                       # Auto-unload after 5 min idle
    temperature: float = 0.7
    max_tokens: int = 512                        # Keep responses concise for voice
    system_prompt: str = (
        "You are HIK, a helpful and concise AI assistant. "
        "You speak in short, natural sentences suitable for voice output. "
        "Be direct, accurate, and conversational. "
        "Avoid long lists or markdown formatting — this is a spoken conversation."
    )


# ─── STT Configuration ──────────────────────────────────────────────────────
@dataclass(frozen=True)
class STTConfig:
    """Faster-Whisper speech-to-text configuration."""
    model_size: str = "base.en"                  # Good accuracy, low RAM (~150MB)
    device: str = "cpu"                          # Apple Silicon runs well on CPU
    compute_type: str = "int8"                   # Quantized for speed
    beam_size: int = 1                           # Greedy decoding = fastest
    language: str = "en"
    vad_filter: bool = True                      # Voice activity detection
    vad_min_silence_duration_ms: int = 500       # Silence threshold to stop recording


# ─── TTS Configuration ──────────────────────────────────────────────────────
@dataclass(frozen=True)
class TTSConfig:
    """Text-to-speech configuration."""
    # macOS native TTS (zero RAM cost)
    macos_voice: str = "Samantha"                # Clear, natural Siri voice
    macos_rate: int = 200                        # Words per minute
    # Windows fallback
    piper_model: str = "en_US-lessac-medium"


# ─── Wake Word Configuration ────────────────────────────────────────────────
@dataclass(frozen=True)
class WakeWordConfig:
    """OpenWakeWord detection configuration."""
    model_name: str = "hey_jarvis"               # Placeholder until "Hey HIK" is trained
    threshold: float = 0.35                      # Detection confidence threshold
    inference_framework: str = "onnx"


# ─── Audio Configuration ────────────────────────────────────────────────────
@dataclass(frozen=True)
class AudioConfig:
    """Microphone and speaker settings."""
    sample_rate: int = 16000                     # Standard for speech models
    channels: int = 1                            # Mono
    chunk_duration_ms: int = 80                  # ~80ms chunks for wake word
    dtype: str = "int16"
    max_recording_seconds: int = 30              # Safety cap on STT recording


# ─── Resource Manager Configuration ─────────────────────────────────────────
@dataclass(frozen=True)
class ResourceConfig:
    """Memory management thresholds."""
    ram_warning_threshold_mb: int = 6000         # Warn at 6GB usage
    ram_critical_threshold_mb: int = 7000        # Force unload at 7GB
    model_idle_timeout_seconds: int = 300        # 5 min idle → unload
    check_interval_seconds: int = 30             # How often to check RAM


# ─── Master Config ───────────────────────────────────────────────────────────
@dataclass
class HIKConfig:
    """Top-level configuration container."""
    llm: LLMConfig = field(default_factory=LLMConfig)
    stt: STTConfig = field(default_factory=STTConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    wakeword: WakeWordConfig = field(default_factory=WakeWordConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    resource: ResourceConfig = field(default_factory=ResourceConfig)
    debug: bool = False


# Singleton instance
config = HIKConfig()
