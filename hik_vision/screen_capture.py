"""
HIK AI — Screen Capture

Captures screenshots for vision analysis.
Uses native macOS screencapture (zero RAM, zero dependencies).
"""

import asyncio
import platform
import structlog
from pathlib import Path
from datetime import datetime
from typing import Optional

from hik_core.config import DATA_DIR

logger = structlog.get_logger(__name__)

_SCREENSHOTS_DIR = DATA_DIR / "screenshots"
_SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)


class ScreenCapture:
    """
    Cross-platform screenshot capture.
    macOS: Uses native `screencapture` command (zero dependencies).
    """

    async def capture_full_screen(self, filename: Optional[str] = None) -> Optional[str]:
        """
        Capture the full screen.

        Args:
            filename: Optional filename. Defaults to timestamped name.

        Returns:
            Absolute path to the saved screenshot, or None on failure.
        """
        if not filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"screen_{timestamp}.png"

        save_path = str(_SCREENSHOTS_DIR / filename)

        if platform.system() == "Darwin":
            return await self._capture_macos(save_path)
        elif platform.system() == "Windows":
            return await self._capture_windows(save_path)

        logger.warning("screen_capture.unsupported_platform")
        return None

    async def capture_window(self, filename: Optional[str] = None) -> Optional[str]:
        """Capture the frontmost window only (macOS)."""
        if not filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"window_{timestamp}.png"

        save_path = str(_SCREENSHOTS_DIR / filename)

        if platform.system() == "Darwin":
            # -l flag captures the frontmost window
            process = await asyncio.create_subprocess_exec(
                "screencapture", "-x", "-w", save_path,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await process.communicate()
            if process.returncode == 0:
                logger.info("screen_capture.window_captured", path=save_path)
                return save_path

        return None

    async def _capture_macos(self, save_path: str) -> Optional[str]:
        """macOS screenshot via `screencapture`."""
        try:
            process = await asyncio.create_subprocess_exec(
                "screencapture", "-x", save_path,  # -x suppresses shutter sound
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await process.communicate()

            if process.returncode == 0:
                logger.info("screen_capture.captured", path=save_path)
                return save_path
            else:
                error = stderr.decode().strip() if stderr else "Unknown error"
                logger.error("screen_capture.failed", error=error)
                return None
        except Exception as e:
            logger.error("screen_capture.error", error=str(e))
            return None

    async def _capture_windows(self, save_path: str) -> Optional[str]:
        """Windows screenshot via PowerShell."""
        try:
            ps_script = f"""
            Add-Type -AssemblyName System.Windows.Forms
            $screen = [System.Windows.Forms.Screen]::PrimaryScreen
            $bitmap = New-Object System.Drawing.Bitmap($screen.Bounds.Width, $screen.Bounds.Height)
            $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
            $graphics.CopyFromScreen($screen.Bounds.Location, [System.Drawing.Point]::Empty, $screen.Bounds.Size)
            $bitmap.Save('{save_path}')
            $graphics.Dispose()
            $bitmap.Dispose()
            """
            process = await asyncio.create_subprocess_exec(
                "powershell", "-Command", ps_script,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await process.wait()

            if process.returncode == 0:
                logger.info("screen_capture.captured", path=save_path)
                return save_path
            return None
        except Exception as e:
            logger.error("screen_capture.error", error=str(e))
            return None

    @staticmethod
    def get_screenshots_dir() -> str:
        """Return the screenshots directory path."""
        return str(_SCREENSHOTS_DIR)
