"""
HIK AI — Orchestrator (v3)

The brain of the system. Coordinates the entire execution pipeline:
Wake Word → STT → Intent → LLM/Tool → Streaming TTS

Now integrates:
- Semantic memory (FAISS + SQLite)
- Web search (DuckDuckGo)
- Desktop automation
- File tools
- State management
- Memory-enriched LLM prompts
- Autonomous planning & multi-step workflows
"""

import asyncio
import structlog
from typing import Optional

from hik_core.config import config
from hik_core.event_bus import EventBus
from hik_core.resource_manager import ResourceManager
from hik_core.state_manager import StateManager, HIKState
from hik_voice.audio_router import AudioRouter
from hik_voice.wakeword import WakeWordDetector
from hik_voice.stt import SpeechToText
from hik_voice.tts import TextToSpeech
from hik_voice.streaming_buffer import StreamingBuffer
from hik_agents.reasoning_agent import ReasoningAgent
from hik_agents.intent_router import IntentRouter, IntentType
from hik_agents.planner import PlannerAgent
from hik_agents.workflow_engine import WorkflowEngine
from hik_tools.system_tools import SystemTools
from hik_tools.file_tools import FileTools
from hik_tools.search_tools import SearchTools
from hik_memory.semantic_memory import SemanticMemory
from hik_memory.retrieval import MemoryRetrieval
from hik_automation.desktop_control import DesktopControl
from hik_vision.vision_analyzer import VisionAnalyzer
from hik_core.websocket_server import WebSocketServer

logger = structlog.get_logger(__name__)


class Orchestrator:
    """
    The main lifecycle manager for HIK AI.
    Wires up all modules, subscribes to events, and runs the
    wake-listen-think-speak loop.
    """

    def __init__(self) -> None:
        # Core
        self._event_bus = EventBus()
        self._resource_manager = ResourceManager(
            ollama_host=config.llm.ollama_host,
            ram_warning_mb=config.resource.ram_warning_threshold_mb,
            ram_critical_mb=config.resource.ram_critical_threshold_mb,
            check_interval=config.resource.check_interval_seconds,
        )
        self._state = StateManager()

        # GUI Bridge
        self._ws = WebSocketServer(port=8765)
        self._state.add_listener(lambda s: self._ws.broadcast("state_change", {"state": s}))
        self._ws.on("wake_trigger", self._on_ui_wake_trigger)
        self._ws.on("connect", self._on_ui_connected)
        self._ws.on("settings_change", self._on_ui_settings_change)

        # Network Mode Status
        self._network_mode = "auto"
        self._online_mode = False
        self._network_task = None

        # Voice
        self._audio_router = AudioRouter()
        self._wakeword = WakeWordDetector()
        self._stt = SpeechToText()
        self._tts = TextToSpeech(audio_router=self._audio_router)
        self._tts.on_speech = lambda text: self._ws.broadcast("chat", {"role": "bot", "text": text})

        # Intelligence
        self._reasoning = ReasoningAgent()
        self._intent_router = IntentRouter()

        # Memory
        self._memory = SemanticMemory()
        self._retrieval: Optional[MemoryRetrieval] = None

        # Tools
        self._system_tools = SystemTools()
        self._file_tools = FileTools()
        self._search_tools = SearchTools()
        self._desktop_control = DesktopControl()

        # Planning & Workflow
        self._planner = PlannerAgent()
        self._workflow_engine = WorkflowEngine(resource_manager=self._resource_manager)

        # Vision
        self._vision = VisionAnalyzer()

        # State
        self._running = False
        self._gui_process: Optional[asyncio.subprocess.Process] = None
        self._active_timers: dict[str, asyncio.Task] = {}

    async def start(self) -> None:
        """Boot up all systems and start the main loop."""
        logger.info("orchestrator.starting", model=config.llm.primary_model)

        # Print startup banner
        self._print_banner()

        # Initialize memory
        try:
            await self._memory.initialize()
            self._retrieval = MemoryRetrieval(self._memory)
            logger.info("orchestrator.memory_initialized")
        except Exception as e:
            logger.warning("orchestrator.memory_init_failed", error=str(e))
            # Memory is optional — continue without it

        # Start resource monitor
        await self._resource_manager.start_monitoring()

        # Start WebSocket server
        await self._ws.start()

        # Start GUI automatically
        try:
            import os
            gui_cwd = os.path.join(os.getcwd(), "hik_gui")
            self._gui_process = await asyncio.create_subprocess_exec(
                "npm", "start",
                cwd=gui_cwd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            logger.info("orchestrator.gui_started")
        except Exception as e:
            logger.error("orchestrator.gui_failed", error=str(e))

        # Start microphone
        await self._audio_router.start_mic_stream()

        # Greet the user
        await self._tts.speak("HIK online. All systems ready.")

        self._running = True
        self._state.set_state(HIKState.IDLE)

        # Start periodic network checking task
        self._network_task = asyncio.create_task(self._periodic_network_check())

        # Start the main wake word listening loop
        try:
            await self._main_loop()
        except KeyboardInterrupt:
            logger.info("orchestrator.keyboard_interrupt")
        finally:
            await self.shutdown()

    async def _main_loop(self) -> None:
        """
        The core loop:
        1. Listen for wake word
        2. Record user speech
        3. Route intent
        4. Execute (LLM or Tool)
        5. Speak response
        6. Update memory
        7. Return to listening
        """
        while self._running:
            self._state.set_state(HIKState.IDLE)
            logger.info("orchestrator.listening_for_wakeword")
            print("\n🔵 Listening for wake word...")

            # Drain any stale audio left from the previous session
            self._audio_router.drain_queue()

            # Wait for wake word
            await self._wakeword.listen(
                audio_stream=self._audio_router.audio_stream(),
                on_detected=self._on_wake_word_detected,
            )

    async def _on_ui_wake_trigger(self, data: dict) -> None:
        """Called when the GUI sends a wake trigger."""
        # Stop the wakeword detector to unblock the main loop
        if self._state.state == HIKState.IDLE:
            await self._on_wake_word_detected({"confidence": 1.0})

    async def _on_wake_word_detected(self, data: dict) -> None:
        """Called when the wake word is detected. Enters continuous conversation loop."""
        self._wakeword.stop()
        confidence = data.get("confidence", 0)
        logger.info("orchestrator.wake_word_detected", confidence=confidence)

        print(f"🟢 Wake word detected! (confidence: {confidence:.2f})")

        # Play acknowledgment only once when waking up
        await self._tts.speak("Yes?")

        consecutive_silence = 0  # Track how many times in a row we got no speech
        max_silence_retries = 2  # Give the user this many chances before sleeping

        while self._running:
            self._state.set_state(HIKState.LISTENING)

            # Record and transcribe user command
            print("🎤 Listening...")
            user_text = await self._stt.record_and_transcribe(self._audio_router)

            if not user_text:
                consecutive_silence += 1
                if consecutive_silence < max_silence_retries:
                    # Give the user another chance — they might be thinking
                    print("🤔 Didn't catch that. Still listening...")
                    await self._tts.speak("I'm still here. Go ahead.")
                    continue
                else:
                    # Exhausted retries — go back to wake word listening
                    print("💤 No command heard. Returning to wake word listening.")
                    self._ws.broadcast("chat", {"role": "bot", "text": "Going to sleep."})
                    await self._tts.speak("Going to sleep.")
                    break

            # Got valid speech — reset the silence counter
            consecutive_silence = 0
            print(f"📝 You said: {user_text}")
            self._ws.broadcast("chat", {"role": "user", "text": user_text})

            # Save user turn to memory
            try:
                await self._memory.save_conversation_turn(
                    self._state.session_id, "user", user_text
                )
            except Exception:
                pass  # Memory is best-effort

            # Route intent
            intent = self._intent_router.classify(user_text)
            logger.info(
                "orchestrator.intent_classified",
                type=intent.type.value,
                action=intent.action,
                target=intent.target,
            )

            # If user wants to sleep/stop, exit the conversation loop and shutdown
            if intent.action == "goodbye":
                self._state.set_state(HIKState.EXECUTING)
                print("💤 Goodbye intent detected. Shutting down...")
                self._ws.broadcast("chat", {"role": "bot", "text": "Goodbye."})
                await self._tts.speak("Goodbye.")
                self._running = False
                break

            # Execute based on intent
            await self._execute_intent(intent)

            # Increment interaction counter
            self._state.increment_interaction()

    async def _execute_intent(self, intent) -> None:
        """Execute the classified intent."""
        self._state.set_state(HIKState.EXECUTING)

        if intent.type == IntentType.SYSTEM_COMMAND:
            await self._handle_system_command(intent)

        elif intent.type == IntentType.CONVERSATION:
            await self._handle_conversation(intent)

        elif intent.type == IntentType.SEARCH:
            await self._handle_search(intent)

        elif intent.type == IntentType.FILE_OPERATION:
            await self._handle_file_operation(intent)

        elif intent.type == IntentType.COMPLEX_TASK:
            await self._handle_complex_task(intent)

        elif intent.type == IntentType.VISION:
            await self._handle_vision(intent)

        else:
            await self._handle_conversation(intent)

    async def _handle_system_command(self, intent) -> None:
        """Handle direct system commands (open app, volume, etc.)."""
        action = intent.action
        target = intent.target

        if action == "open_app" and target:
            result = await self._system_tools.open_app(target)
            print(f"⚙️  {result}")
            await self._tts.speak(result)

        elif action == "close_app" and target:
            result = await self._system_tools.close_app(target)
            print(f"⚙️  {result}")
            await self._tts.speak(result)

        elif action == "goodbye":
            print("👋 Goodbye!")
            await self._tts.speak("Goodbye! See you later.")
            # Save memory before shutdown
            try:
                await self._memory.save()
            except Exception:
                pass
            self._running = False

        elif action == "set_volume" and target:
            try:
                level = int(target)
                result = await self._system_tools.set_volume(level)
                print(f"⚙️  {result}")
                await self._tts.speak(result)
            except ValueError:
                await self._tts.speak("Volume target is not a valid number.")

        elif action == "change_volume" and target:
            result = await self._system_tools.change_volume(target)
            print(f"⚙️  {result}")
            await self._tts.speak(result)

        elif action == "mute":
            result = await self._system_tools.mute()
            print(f"⚙️  {result}")
            await self._tts.speak(result)

        elif action == "unmute":
            result = await self._system_tools.unmute()
            print(f"⚙️  {result}")
            await self._tts.speak(result)

        elif action == "set_brightness" and target:
            try:
                level = int(target)
                result = await self._system_tools.set_brightness(level)
                print(f"⚙️  {result}")
                await self._tts.speak(result)
            except ValueError:
                await self._tts.speak("Brightness target is not a valid number.")

        elif action == "change_brightness" and target:
            result = await self._system_tools.change_brightness(target)
            print(f"⚙️  {result}")
            await self._tts.speak(result)

        elif action == "set_timer" and target:
            import re
            match = re.search(r"(\d+)\s*(sec|second|min|minute|hr|hour|s|m|h)s?", target.lower())
            if match:
                val = int(match.group(1))
                unit = match.group(2)
                duration = val
                if unit in ["m", "min", "minute"]:
                    duration = val * 60
                elif unit in ["h", "hr", "hour"]:
                    duration = val * 3600
                
                if "timer" in self._active_timers:
                    self._active_timers["timer"].cancel()
                
                task = asyncio.create_task(self._run_timer(duration, target))
                self._active_timers["timer"] = task
                
                result = f"Timer set for {target}."
                print(f"⚙️  {result}")
                await self._tts.speak(result)
            else:
                await self._tts.speak("I couldn't parse the duration for the timer.")

        elif action == "cancel_timer":
            if "timer" in self._active_timers:
                self._active_timers["timer"].cancel()
                del self._active_timers["timer"]
                result = "Timer cancelled."
            else:
                result = "No active timer to cancel."
            print(f"⚙️  {result}")
            await self._tts.speak(result)

        else:
            await self._handle_conversation(intent)

    async def _run_timer(self, duration: int, label: str) -> None:
        """Run a timer in the background."""
        try:
            await asyncio.sleep(duration)
            msg = f"Timer of {label} is finished! Time is up!"
            print(f"\n🔔 {msg}")
            self._ws.broadcast("chat", {"role": "bot", "text": msg})
            # Send macOS notification (works independently of TTS/STT state)
            try:
                await self._system_tools.send_notification("HIK Timer", msg)
            except Exception:
                pass
            # Speak the alert — use create_task so it doesn't deadlock
            # if the main loop is blocked inside STT recording
            asyncio.create_task(self._speak_timer_alert())
        except asyncio.CancelledError:
            pass
        finally:
            self._active_timers.pop("timer", None)

    async def _speak_timer_alert(self) -> None:
        """Speak the timer alert, interrupting any active STT recording if needed."""
        try:
            await self._tts.speak("Timer finished! Time is up!")
        except Exception as e:
            logger.warning("orchestrator.timer_tts_failed", error=str(e))

    async def _handle_conversation(self, intent) -> None:
        """
        Handle conversational queries via the LLM.
        Uses streaming buffer for real-time TTS.
        Enriches prompts with memory context.
        """
        user_text = intent.raw_text
        self._state.set_state(HIKState.THINKING)
        print("🧠 Thinking...")

        # Create streaming buffer for real-time TTS
        buffer = StreamingBuffer(self._tts)
        await buffer.start()

        self._state.set_state(HIKState.SPEAKING)

        # Stream tokens from LLM → buffer → TTS
        async for token in self._reasoning.think(user_text):
            await buffer.feed(token)

        # Flush remaining text
        await buffer.flush()

        # Log the full response
        full_response = buffer.get_full_response()
        print(f"💬 HIK: {full_response}")

        # Save assistant response to memory
        try:
            await self._memory.save_conversation_turn(
                self._state.session_id, "assistant", full_response
            )
            # Store important facts in vector memory
            if len(full_response) > 50:
                await self._memory.remember(
                    f"User asked: {user_text[:100]}. HIK answered: {full_response[:200]}",
                    category="conversation",
                )
        except Exception:
            pass  # Memory is best-effort

        buffer.reset()

    async def _handle_search(self, intent) -> None:
        """Handle web search requests."""
        query = intent.target or intent.raw_text
        print(f"🔍 Searching: {query}")
        self._state.set_state(HIKState.EXECUTING)

        # Try lightweight search first
        results = await self._search_tools.quick_search(query)
        formatted = await self._search_tools.format_results_for_llm(results)

        if results and results[0].get("source") == "instant_answer":
            # Direct answer — speak it
            answer = results[0]["snippet"]
            print(f"📋 {answer}")
            await self._tts.speak(answer)
        else:
            # Ask LLM to summarize the search results
            summary_prompt = (
                f"Based on these search results for '{query}', "
                f"give a brief spoken summary:\n\n{formatted}"
            )
            self._state.set_state(HIKState.THINKING)
            print("🧠 Summarizing results...")

            buffer = StreamingBuffer(self._tts)
            await buffer.start()

            self._state.set_state(HIKState.SPEAKING)
            async for token in self._reasoning.think(summary_prompt):
                await buffer.feed(token)

            await buffer.flush()
            full_response = buffer.get_full_response()
            print(f"💬 HIK: {full_response}")
            buffer.reset()

    async def _handle_file_operation(self, intent) -> None:
        """Handle file system operations."""
        action = intent.action
        target = intent.target
        self._state.set_state(HIKState.EXECUTING)

        if target:
            import re
            from pathlib import Path
            # Strip trailing periods
            target = target.rstrip(".")
            # Clean leading noise like "named ", "called "
            target = re.sub(r"^(?:named|called)\s+", "", target, flags=re.IGNORECASE).strip()
            # Check if desktop is mentioned, and target is not already an explicit absolute/home path
            if "desktop" in target.lower() and not (target.startswith("~") or target.startswith("/")):
                # Strip verbal constructs ending in "desktop"
                target = re.sub(r"\s+(?:on|to)\s+(?:the\s+)?desktop", "", target, flags=re.IGNORECASE).strip()
                # Resolve to absolute macOS Desktop path
                target = str(Path.home() / "Desktop" / target)

        if action == "create_directory" and target:
            result = await self._file_tools.create_directory(target)
            print(f"📁 {result}")
            await self._tts.speak(result)

        elif action == "create_file" and target:
            result = await self._file_tools.create_file(target)
            print(f"📄 {result}")
            await self._tts.speak(result)

        elif action == "find" and target:
            results = await self._file_tools.find_files(str(target), "*")
            if results:
                count = len(results)
                await self._tts.speak(f"Found {count} items matching {target}.")
            else:
                await self._tts.speak(f"No files found matching {target}.")

        elif action == "delete" and target:
            # Always ask for confirmation
            await self._tts.speak(
                f"Are you sure you want to delete {target}? "
                f"Say the command again with 'confirm' to proceed."
            )

        else:
            await self._tts.speak("I can help with files. What would you like to do?")

    async def _handle_complex_task(self, intent) -> None:
        """
        Handle complex multi-step tasks using the Planner + Workflow Engine.
        This is the autonomous agent pathway.
        """
        user_text = intent.raw_text
        self._state.set_state(HIKState.THINKING)
        print("🧩 Planning multi-step task...")
        await self._tts.speak("Let me think about how to approach this.")

        # Step 1: Generate a plan
        plan = await self._planner.create_plan(user_text)

        # Show the plan
        print(f"📋 Plan ({len(plan.steps)} steps):")
        for step in plan.steps:
            print(f"   {step.step_number}. [{step.tool}] {step.action}: {step.input_text[:60]}")

        # Step 2: Execute the plan
        self._state.set_state(HIKState.EXECUTING)

        async def on_speak(text: str):
            await self._tts.speak(text)

        async def on_step_complete(step):
            print(f"   ✅ Step {step.step_number} done: {step.output[:80] if step.output else 'OK'}")

        executed_plan = await self._workflow_engine.execute(
            plan,
            on_step_complete=on_step_complete,
            on_speak=on_speak,
        )

        # Step 3: Summarize the result
        self._state.set_state(HIKState.SPEAKING)
        final_outputs = [
            step.output for step in executed_plan.steps
            if step.status == "done" and step.output
        ]

        if final_outputs:
            # Use the last step's output as the final answer
            final_result = final_outputs[-1]
            if len(final_result) > 300:
                # Summarize long results via streaming TTS
                buffer = StreamingBuffer(self._tts)
                await buffer.start()
                async for token in self._reasoning.think(
                    f"Briefly summarize this result for voice output:\n{final_result[:1000]}"
                ):
                    await buffer.feed(token)
                await buffer.flush()
                full_response = buffer.get_full_response()
                print(f"💬 HIK: {full_response}")
                buffer.reset()
            else:
                print(f"💬 HIK: {final_result}")
                await self._tts.speak(final_result)
        else:
            await self._tts.speak("I completed the task, but didn't get a clear result.")

        # Save to memory
        try:
            await self._memory.remember(
                f"Completed task: {user_text[:100]}. Result: {final_outputs[-1][:200] if final_outputs else 'done'}",
                category="task",
            )
        except Exception:
            pass

    async def _handle_vision(self, intent) -> None:
        """Handle vision/screen reading requests."""
        action = intent.action
        self._state.set_state(HIKState.EXECUTING)

        if action == "screenshot":
            from hik_vision.screen_capture import ScreenCapture
            capture = ScreenCapture()
            path = await capture.capture_full_screen()
            if path:
                print(f"📸 Screenshot saved: {path}")
                await self._tts.speak("Screenshot taken and saved.")
            else:
                await self._tts.speak(
                    "I couldn't take a screenshot. You may need to grant Screen Recording permission."
                )

        elif action in ("read_screen", "ocr"):
            print("👁️  Analyzing screen...")
            await self._tts.speak("Let me look at your screen.")

            answer = await self._vision.analyze_screen(intent.raw_text)
            print(f"💬 HIK: {answer}")
            await self._tts.speak(answer)

        elif action == "detect_objects":
            from hik_vision.screen_capture import ScreenCapture
            from hik_vision.object_detection import ObjectDetector

            capture = ScreenCapture()
            path = await capture.capture_full_screen()
            if path:
                detector = ObjectDetector()
                if await detector.is_available():
                    description = await detector.detect_and_describe(path)
                    print(f"💬 HIK: {description}")
                    await self._tts.speak(description)
                else:
                    await self._tts.speak(
                        "Object detection is not installed yet. "
                        "Run pip install ultralytics opencv-python-headless."
                    )
            else:
                await self._tts.speak("I couldn't capture the screen.")

        else:
            # Default: try screen reading
            answer = await self._vision.analyze_screen(intent.raw_text)
            print(f"💬 HIK: {answer}")
            await self._tts.speak(answer)

    async def _on_ui_connected(self) -> None:
        """Called when a new GUI WebSocket client connects."""
        logger.info("orchestrator.ui_connected")
        await self._check_network_status()
        self._broadcast_status()

    async def _on_ui_settings_change(self, settings: dict) -> None:
        """Called when settings are changed in the GUI."""
        logger.info("orchestrator.settings_change", settings=settings)
        
        if "network_mode" in settings:
            self._network_mode = settings["network_mode"]
            
        if "sensitivity" in settings:
            sens = float(settings["sensitivity"])
            # Map high sensitivity (1.0) to low threshold (0.05) and low sensitivity (0.0) to high threshold (0.95)
            threshold = max(0.05, min(0.95, 1.0 - sens))
            self._wakeword.set_threshold(threshold)
            
        if "tts_speed" in settings:
            speed = float(settings["tts_speed"])
            self._tts.set_speed(speed)
            
        await self._check_network_status()
        self._broadcast_status()

    async def _check_network_status(self) -> None:
        """Evaluate network connectivity based on current settings."""
        if self._network_mode == "offline":
            self._online_mode = False
            return

        has_internet = await self._is_internet_available()
        if self._network_mode == "online":
            self._online_mode = has_internet
        else: # "auto"
            self._online_mode = has_internet

    async def _is_internet_available(self) -> bool:
        """Performs a non-blocking check to see if an internet connection exists."""
        import socket
        try:
            def _check():
                try:
                    s = socket.create_connection(("8.8.8.8", 53), timeout=2.0)
                    s.close()
                    return True
                except OSError:
                    return False
            return await asyncio.to_thread(_check)
        except Exception:
            return False

    def _broadcast_status(self) -> None:
        """Broadcast the current online/offline status to the GUI."""
        sensitivity = 1.0 - self._wakeword._threshold
        rate = getattr(self._tts, "_rate_override", config.tts.macos_rate)
        tts_speed = rate / config.tts.macos_rate

        self._ws.broadcast(
            "status",
            {
                "online_mode": self._online_mode,
                "network_mode": self._network_mode,
                "sensitivity": sensitivity,
                "tts_speed": tts_speed,
            }
        )

    async def _periodic_network_check(self) -> None:
        """Periodically evaluate network connectivity and broadcast status."""
        while self._running:
            await self._check_network_status()
            self._broadcast_status()
            await asyncio.sleep(15.0)

    async def shutdown(self) -> None:
        """Gracefully shut down all systems."""
        self._state.set_state(HIKState.SHUTTING_DOWN)
        logger.info("orchestrator.shutting_down")
        print("\n🔴 Shutting down HIK...")

        self._running = False
        
        # Cancel all active timers
        for label, task in list(self._active_timers.items()):
            task.cancel()
        self._active_timers.clear()

        if self._network_task:
            self._network_task.cancel()
            try:
                await self._network_task
            except asyncio.CancelledError:
                pass
        self._wakeword.stop()
        await self._audio_router.stop_mic_stream()
        await self._resource_manager.stop_monitoring()
        await self._ws.stop()

        # Stop GUI
        if self._gui_process:
            try:
                self._gui_process.terminate()
                await self._gui_process.wait()
            except ProcessLookupError:
                pass

        # Persist memory
        try:
            await self._memory.save()
            logger.info("orchestrator.memory_saved")
        except Exception as e:
            logger.warning("orchestrator.memory_save_failed", error=str(e))

        # Clean up workflow engine
        try:
            await self._workflow_engine.cleanup()
        except Exception:
            pass

        logger.info("orchestrator.shutdown_complete")
        print("✅ HIK offline. Goodbye!")

    @staticmethod
    def _print_banner() -> None:
        """Print the startup banner."""
        banner = """
╔══════════════════════════════════════════════════╗
║                                                  ║
║              H I K   A I  v4.0                   ║
║         Autonomous AI Operating Assistant        ║
║                                                  ║
║   Voice • Memory • Search • Planning • Vision    ║
║   Offline-First • Low-Memory • Autonomous        ║
║                                                  ║
╚══════════════════════════════════════════════════╝
        """
        print(banner)
