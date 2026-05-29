"""
HIK AI — Desktop Control

Cross-platform desktop automation.
macOS: Uses AppleScript/osascript for native, fast, zero-RAM execution.
Windows: Falls back to PyAutoGUI.
"""

import asyncio
import platform
import subprocess
import structlog
from typing import Optional

logger = structlog.get_logger(__name__)


class DesktopControl:
    """
    Desktop automation layer.
    Prioritizes native OS commands over PyAutoGUI for reliability and speed.
    """

    # ─── Window Management ───────────────────────────────────────────────

    async def get_active_window(self) -> str:
        """Get the name of the currently active window."""
        if platform.system() == "Darwin":
            script = (
                'tell application "System Events" to get name of '
                'first application process whose frontmost is true'
            )
            return await self._run_osascript(script)
        return "Unknown"

    async def list_running_apps(self) -> list[str]:
        """List all running applications."""
        if platform.system() == "Darwin":
            script = (
                'tell application "System Events" to get name of '
                'every application process whose background only is false'
            )
            result = await self._run_osascript(script)
            if result:
                return [app.strip() for app in result.split(",")]
        return []

    async def activate_app(self, app_name: str) -> str:
        """Bring an app to the foreground."""
        if platform.system() == "Darwin":
            script = f'tell application "{app_name}" to activate'
            await self._run_osascript(script)
            return f"Activated {app_name}"
        return f"Activated {app_name}"

    # ─── Finder Operations ───────────────────────────────────────────────

    async def create_folder(self, path: str) -> str:
        """Create a folder at the specified path."""
        try:
            from pathlib import Path as P
            P(path).mkdir(parents=True, exist_ok=True)
            logger.info("desktop_control.folder_created", path=path)
            return f"Created folder: {path}"
        except Exception as e:
            logger.error("desktop_control.folder_error", error=str(e))
            return f"Error creating folder: {str(e)}"

    async def open_folder(self, path: str) -> str:
        """Open a folder in Finder/Explorer."""
        if platform.system() == "Darwin":
            process = await asyncio.create_subprocess_exec(
                "open", path,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await process.communicate()
            if process.returncode == 0:
                return f"Opened folder: {path}"
            return f"Error: {stderr.decode().strip()}"
        elif platform.system() == "Windows":
            process = await asyncio.create_subprocess_exec(
                "explorer", path,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await process.wait()
            return f"Opened folder: {path}"
        return "Unsupported platform"

    # ─── Screenshot ──────────────────────────────────────────────────────

    async def take_screenshot(self, save_path: str) -> str:
        """Take a screenshot and save it."""
        if platform.system() == "Darwin":
            process = await asyncio.create_subprocess_exec(
                "screencapture", "-x", save_path,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await process.communicate()
            if process.returncode == 0:
                return f"Screenshot saved to {save_path}"
            return f"Screenshot error: {stderr.decode().strip()}"
        return "Screenshot not supported on this platform"

    # ─── System Actions ──────────────────────────────────────────────────

    async def lock_screen(self) -> str:
        """Lock the screen."""
        if platform.system() == "Darwin":
            process = await asyncio.create_subprocess_exec(
                "pmset", "displaysleepnow",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await process.wait()
            return "Screen locked"
        return "Lock not supported"

    async def get_clipboard(self) -> str:
        """Get clipboard contents."""
        if platform.system() == "Darwin":
            process = await asyncio.create_subprocess_exec(
                "pbpaste",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await process.communicate()
            return stdout.decode().strip() if stdout else ""
        return ""

    async def set_clipboard(self, text: str) -> str:
        """Set clipboard contents."""
        if platform.system() == "Darwin":
            process = await asyncio.create_subprocess_exec(
                "pbcopy",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await process.communicate(input=text.encode())
            return "Copied to clipboard"
        return "Clipboard not supported"

    # ─── Keyboard & Mouse (PyAutoGUI fallback) ───────────────────────────

    async def type_text(self, text: str) -> str:
        """Type text using keyboard simulation."""
        try:
            import pyautogui
            await asyncio.to_thread(pyautogui.typewrite, text, interval=0.02)
            return f"Typed: {text[:30]}"
        except ImportError:
            logger.warning("desktop_control.pyautogui_not_available")
            return "PyAutoGUI not installed"

    async def hotkey(self, *keys: str) -> str:
        """Press a keyboard shortcut."""
        try:
            import pyautogui
            await asyncio.to_thread(pyautogui.hotkey, *keys)
            return f"Pressed: {'+'.join(keys)}"
        except ImportError:
            return "PyAutoGUI not installed"

    # ─── Internals ───────────────────────────────────────────────────────

    async def _run_osascript(self, script: str) -> str:
        """Execute an AppleScript command."""
        try:
            process = await asyncio.create_subprocess_exec(
                "osascript", "-e", script,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await process.communicate()
            return stdout.decode().strip() if stdout else ""
        except Exception as e:
            logger.error("desktop_control.osascript_error", error=str(e))
            return f"Error: {str(e)}"
