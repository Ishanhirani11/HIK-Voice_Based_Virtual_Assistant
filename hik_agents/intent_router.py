"""
HIK AI — Intent Router

Fast classification of user intent to decide whether to:
1. Use a lightweight tool (open app, set timer)
2. Send to the LLM for reasoning
3. Trigger a complex multi-step workflow

Uses keyword matching first (zero-cost), falls back to LLM only
when the intent is ambiguous.
"""

import re
import structlog
from typing import Optional
from dataclasses import dataclass
from enum import Enum

logger = structlog.get_logger(__name__)


class IntentType(Enum):
    """Categories of user intent."""
    SYSTEM_COMMAND = "system_command"   # Open app, volume, etc.
    CONVERSATION = "conversation"       # General chat / Q&A
    SEARCH = "search"                   # Web search request
    FILE_OPERATION = "file_operation"   # Create, delete, find files
    COMPLEX_TASK = "complex_task"       # Multi-step autonomous task
    VISION = "vision"                   # Screen reading, OCR, object detection
    AUTOMATION = "automation"           # Simple automation
    UNKNOWN = "unknown"


@dataclass
class Intent:
    """Parsed intent with metadata."""
    type: IntentType
    confidence: float
    action: Optional[str] = None       # Specific action (e.g., "open_app")
    target: Optional[str] = None       # Target object (e.g., "Chrome")
    raw_text: str = ""


# ─── Pattern Definitions ────────────────────────────────────────────────────

_SYSTEM_PATTERNS = [
    # Timers (checked first to avoid "start a timer" matching "open_app")
    (r"\b(?:set|start)?\s*(?:a\s+)?timer\s+(?:for\s+|of\s+)?(\d+\s*(?:second|sec|minute|min|hour|hr|s|m|h)s?)", "set_timer"),
    (r"\b(?:set|start)?\s*(?:a\s+)?(\d+\s*(?:second|sec|minute|min|hour|hr|s|m|h)s?)\s+timer\b", "set_timer"),
    (r"\b(?:stop|cancel|clear|remove)\s+(?:the\s+|my\s+)?timer\b", "cancel_timer"),
    (r"\btimer\s+(?:stop|cancel|clear|off)\b", "cancel_timer"),
    # App launching
    (r"\b(?:open|launch|start|run)\s+(.+)", "open_app"),
    # App closing
    (r"\b(?:close|quit|exit|kill)\s+(.+)", "close_app"),
    # Volume control
    (r"\b(?:set\s+)?(?:volume|sound)\s+(?:set\s+to\s+|to\s+)?(\d+)", "set_volume"),
    (r"\b(?:increase|decrease|raise|lower|turn up|turn down|up|down)\s+(?:the\s+)?(?:volume|sound)\b", "change_volume"),
    (r"\b(?:volume|sound)\s+(?:up|down|increase|decrease|raise|lower|turn up|turn down)\b", "change_volume"),
    (r"\b(?:louder|quieter|softer)\b", "change_volume"),
    (r"\bmute\b", "mute"),
    (r"\bunmute\b", "unmute"),
    # Brightness
    (r"\b(?:set\s+)?brightness\s+(?:set\s+to\s+|to\s+)?(\d+)", "set_brightness"),
    (r"\b(?:increase|decrease|raise|lower|turn up|turn down|up|down|dim)\s+(?:the\s+)?(?:brightness|screen)\b", "change_brightness"),
    (r"\b(?:brightness|screen)\s+(?:up|down|increase|decrease|raise|lower|turn up|turn down)\b", "change_brightness"),
    (r"\b(?:brighter|dimmer)\b", "change_brightness"),
]

_SEARCH_PATTERNS = [
    (r"\b(?:search|google|look up)\s+(?:for\s+)?(.+)", "web_search"),
    (r"\bfind\s+(?:for\s+)?(?!file\b|folder\b|directory\b)(?![^.\s]+\.[a-zA-Z0-9]{2,5}\b)(.+)", "web_search"),
    (r"\bwhat(?:'s| is) the (?:latest|recent|current)\s+(.+)", "web_search"),
]

_FILE_PATTERNS = [
    (r"\b(?:create|make|new)\s+(?:a\s+|new\s+|a\s+new\s+)?(?:folder|directory)\s+(.+)", "create_directory"),
    (r"\b(?:create|make|new)\s+(?:a\s+|new\s+|a\s+new\s+)?file\s+(.+)", "create_file"),
    (r"\b(?:delete|remove)\s+(?:the\s+|a\s+)?(?:file|folder|directory)\s+(.+)", "delete"),
    (r"\b(?:find|locate|where is)\s+(?:the\s+|a\s+)?(?:file\s+|folder\s+|directory\s+)?(.+)", "find"),
]

_GOODBYE_PATTERNS = [
    r"\b(?:bye|goodbye?|see you|good night|that's all|stop(?!\s+(?:the\s+)?timer\b)|shut down)\b",
]

# Multi-step / complex task indicators
_COMPLEXITY_INDICATORS = [
    r"\b(?:and then|after that|then|also|next)\b",       # Chaining words
    r"\b(?:research|investigate|analyze|compare)\b",      # Deep reasoning
    r"\b(?:summarize|summary|write a report)\b",          # Summarization requires reasoning
    r"\b(?:find|search)\b.*\b(?:save|write|create|send|summarize)\b",  # Search + action
    r"\b(?:download|scrape|extract)\b.*\b(?:from|and)\b",    # Scrape + process
    r"\b(?:step.by.step|plan|workflow|automate)\b",        # Explicit planning
]

_VISION_PATTERNS = [
    (r"\bwhat(?:'s| is) on (?:my |the )?screen\b", "read_screen"),
    (r"\bread (?:my |the )?screen\b", "read_screen"),
    (r"\b(?:take a )?screen\s?shot\b", "screenshot"),
    (r"\bwhat (?:do you |can you )?see\b", "read_screen"),
    (r"\bwhat app (?:is|am i) (?:running|using|open)\b", "read_screen"),
    (r"\bocr\b", "ocr"),
    (r"\bdetect objects?\b", "detect_objects"),
]


class IntentRouter:
    """
    Routes user input to the appropriate handler.
    Uses fast regex matching before resorting to LLM classification.
    """

    def classify(self, text: str) -> Intent:
        """
        Classify user intent from text.
        Returns an Intent object with type, action, and target.
        """
        text_lower = text.lower().strip()

        # Check for complex multi-step tasks FIRST
        complexity_score = sum(
            1 for pattern in _COMPLEXITY_INDICATORS
            if re.search(pattern, text_lower)
        )
        if complexity_score >= 2 or (complexity_score >= 1 and len(text_lower.split()) > 15):
            logger.info("intent_router.complex_task_detected", score=complexity_score, text=text[:60])
            return Intent(
                type=IntentType.COMPLEX_TASK,
                confidence=0.8,
                action="plan_and_execute",
                raw_text=text,
            )

        # Check system command patterns BEFORE goodbye
        # (so timer commands like "stop the timer" aren't caught by goodbye)
        for pattern, action in _SYSTEM_PATTERNS:
            match = re.search(pattern, text_lower)
            if match:
                target = match.group(1).strip() if match.lastindex else None
                
                # Normalize targets for volume and brightness shifts
                if action == "change_volume":
                    if not target or target not in ["up", "down"]:
                        if any(w in text_lower for w in ["up", "increase", "raise", "louder", "higher"]):
                            target = "up"
                        else:
                            target = "down"
                elif action == "change_brightness":
                    if not target or target not in ["up", "down"]:
                        if any(w in text_lower for w in ["up", "increase", "raise", "brighter", "higher"]):
                            target = "up"
                        else:
                            target = "down"

                logger.info("intent_router.matched", type="system", action=action, target=target)
                return Intent(
                    type=IntentType.SYSTEM_COMMAND,
                    confidence=0.9,
                    action=action,
                    target=target,
                    raw_text=text,
                )

        # Check goodbye/exit patterns AFTER system commands
        for pattern in _GOODBYE_PATTERNS:
            if re.search(pattern, text_lower):
                return Intent(
                    type=IntentType.SYSTEM_COMMAND,
                    confidence=0.95,
                    action="goodbye",
                    raw_text=text,
                )

        # Check search patterns
        for pattern, action in _SEARCH_PATTERNS:
            match = re.search(pattern, text_lower)
            if match:
                target = match.group(1).strip() if match.lastindex else None
                logger.info("intent_router.matched", type="search", target=target)
                return Intent(
                    type=IntentType.SEARCH,
                    confidence=0.85,
                    action=action,
                    target=target,
                    raw_text=text,
                )

        # Check file operation patterns
        for pattern, action in _FILE_PATTERNS:
            match = re.search(pattern, text_lower)
            if match:
                target = match.group(1).strip() if match.lastindex else None
                logger.info("intent_router.matched", type="file", action=action, target=target)
                return Intent(
                    type=IntentType.FILE_OPERATION,
                    confidence=0.85,
                    action=action,
                    target=target,
                    raw_text=text,
                )

        # Check vision patterns
        for pattern, action in _VISION_PATTERNS:
            match = re.search(pattern, text_lower)
            if match:
                logger.info("intent_router.matched", type="vision", action=action)
                return Intent(
                    type=IntentType.VISION,
                    confidence=0.9,
                    action=action,
                    raw_text=text,
                )
        # Default: send to LLM for conversation
        logger.info("intent_router.defaulting_to_conversation", text=text[:60])
        return Intent(
            type=IntentType.CONVERSATION,
            confidence=0.7,
            raw_text=text,
        )
