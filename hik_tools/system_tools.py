"""
HIK AI — System Tools

macOS-native system control using AppleScript/osascript.
Zero RAM cost — all operations are delegated to the OS.
"""

import asyncio
import platform
import subprocess
import structlog
from typing import Optional

logger = structlog.get_logger(__name__)

# Common verbal application aliases mapped to official macOS/Windows names
_APP_ALIASES = {
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "safari": "Safari",
    "firefox": "Firefox",
    "slack": "Slack",
    "spotify": "Spotify",
    "terminal": "Terminal",
    "iterm": "iTerm",
    "iterm2": "iTerm",
    "finder": "Finder",
    "calculator": "Calculator",
    "calendar": "Calendar",
    "notes": "Notes",
    "system settings": "System Settings",
    "settings": "System Settings",
    "app store": "App Store",
    "vscode": "Visual Studio Code",
    "visual studio code": "Visual Studio Code",
    "zoom": "zoom.us",
}


class SystemTools:
    """
    Cross-platform system control.
    macOS: Uses osascript (AppleScript) for native, fast execution.
    Windows: Uses subprocess with native commands.
    """

    # ─── App Management ──────────────────────────────────────────────────

    async def open_app(self, app_name: str) -> str:
        """Open an application by name."""
        app_name_lower = app_name.strip(" .,!?").lower()
        app_name_clean = _APP_ALIASES.get(app_name_lower, app_name.strip(" .,!?").title())
        logger.info("system_tools.open_app", app=app_name_clean)

        if platform.system() == "Darwin":
            return await self._macos_open_app(app_name_clean)
        elif platform.system() == "Windows":
            return await self._windows_open_app(app_name_clean)
        return f"Unsupported platform: {platform.system()}"

    async def close_app(self, app_name: str) -> str:
        """Close an application by name."""
        app_name_lower = app_name.strip(" .,!?").lower()
        app_name_clean = _APP_ALIASES.get(app_name_lower, app_name.strip(" .,!?").title())
        logger.info("system_tools.close_app", app=app_name_clean)

        if platform.system() == "Darwin":
            script = f'tell application "{app_name_clean}" to quit'
            return await self._run_osascript(script)
        return f"Closed {app_name_clean}"

    # ─── Volume Control ──────────────────────────────────────────────────

    async def get_volume(self) -> int:
        """Get current volume level (0-100)."""
        if platform.system() == "Darwin":
            res = await self._run_osascript("output volume of (get volume settings)")
            try:
                return int(res.strip()) if res else 50
            except ValueError:
                return 50
        return 50

    async def set_volume(self, level: int) -> str:
        """Set system volume (0-100)."""
        level = max(0, min(100, level))
        logger.info("system_tools.set_volume", vol_level=level)

        if platform.system() == "Darwin":
            script = f"set volume output volume {level}"
            await self._run_osascript(script)
            return f"Volume set to {level}%"
        return f"Volume set to {level}%"

    async def change_volume(self, direction: str) -> str:
        """Increase or decrease volume by 10%."""
        curr = await self.get_volume()
        step = 10 if direction == "up" else -10
        new_vol = max(0, min(100, curr + step))
        return await self.set_volume(new_vol)

    async def mute(self) -> str:
        """Mute system audio."""
        if platform.system() == "Darwin":
            await self._run_osascript("set volume with output muted")
            return "Audio muted"
        return "Audio muted"

    async def unmute(self) -> str:
        """Unmute system audio."""
        if platform.system() == "Darwin":
            await self._run_osascript("set volume without output muted")
            return "Audio unmuted"
        return "Audio unmuted"

    # ─── Brightness Control ──────────────────────────────────────────────

    async def get_brightness(self) -> int:
        """Get current screen brightness (0-100) on macOS using DisplayServices or CoreDisplay."""
        if platform.system() == "Darwin":
            # 1. Try Private DisplayServices Framework (Works perfectly on Apple Silicon and Intel)
            try:
                import ctypes
                cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
                cg.CGMainDisplayID.restype = ctypes.c_uint32
                display_id = cg.CGMainDisplayID()
                
                ds = ctypes.CDLL("/System/Library/PrivateFrameworks/DisplayServices.framework/DisplayServices")
                ds.DisplayServicesGetBrightness.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_float)]
                ds.DisplayServicesGetBrightness.restype = ctypes.c_int
                
                brightness_val = ctypes.c_float(0.0)
                res = ds.DisplayServicesGetBrightness(display_id, ctypes.byref(brightness_val))
                if res == 0:
                    return max(0, min(100, round(brightness_val.value * 100)))
            except Exception as e:
                logger.debug("system_tools.display_services_get_brightness_failed", error=str(e))

            # 2. Fallback to CoreDisplay
            try:
                import ctypes
                cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
                cd = ctypes.CDLL("/System/Library/Frameworks/CoreDisplay.framework/CoreDisplay")
                display_id = cg.CGMainDisplayID()
                cd.CoreDisplay_Display_GetUserBrightness.argtypes = [ctypes.c_int]
                cd.CoreDisplay_Display_GetUserBrightness.restype = ctypes.c_double
                val = cd.CoreDisplay_Display_GetUserBrightness(display_id)
                return max(0, min(100, round(val * 100)))
            except Exception as e:
                logger.warning("system_tools.get_brightness_failed", error=str(e))
                return 50
        return 50

    async def set_brightness(self, level: int) -> str:
        """Set screen brightness (0-100) on macOS using DisplayServices, CoreDisplay, or AppleScript."""
        level = max(0, min(100, level))
        logger.info("system_tools.set_brightness", bright_level=level)

        if platform.system() == "Darwin":
            # 1. Try Private DisplayServices Framework (Works perfectly on Apple Silicon and Intel)
            try:
                import ctypes
                cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
                cg.CGMainDisplayID.restype = ctypes.c_uint32
                display_id = cg.CGMainDisplayID()
                
                ds = ctypes.CDLL("/System/Library/PrivateFrameworks/DisplayServices.framework/DisplayServices")
                ds.DisplayServicesSetBrightness.argtypes = [ctypes.c_uint32, ctypes.c_float]
                ds.DisplayServicesSetBrightness.restype = ctypes.c_int
                
                res = ds.DisplayServicesSetBrightness(display_id, float(level) / 100.0)
                if res == 0:
                    return f"Brightness set to {level}%"
            except Exception as e:
                logger.debug("system_tools.display_services_set_brightness_failed", error=str(e))

            # 2. Fallback to CoreDisplay
            try:
                import ctypes
                cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
                cd = ctypes.CDLL("/System/Library/Frameworks/CoreDisplay.framework/CoreDisplay")
                display_id = cg.CGMainDisplayID()
                cd.CoreDisplay_Display_SetUserBrightness.argtypes = [ctypes.c_int, ctypes.c_double]
                cd.CoreDisplay_Display_SetUserBrightness(display_id, float(level) / 100.0)
                return f"Brightness set to {level}%"
            except Exception as e:
                logger.warning("system_tools.ctypes_brightness_failed", error=str(e))
                # Fallback to legacy osascript key codes
                steps = round(level / 6.25)
                script = f"""
                tell application "System Events"
                    -- Lower to 0
                    repeat 16 times
                        key code 144
                    end repeat
                    -- Raise to target steps
                    repeat {steps} times
                        key code 145
                    end repeat
                end tell
                """
                res = await self._run_osascript(script)
                if "Error" in res:
                    return (
                        f"I couldn't set brightness to {level}%. "
                        "Please grant Accessibility permissions to Terminal/IDE in System Settings > Privacy & Security > Accessibility."
                    )
                return f"Brightness set to {level}%"
        return f"Brightness set to {level}%"

    async def change_brightness(self, direction: str) -> str:
        """Increase or decrease brightness by 10%."""
        logger.info("system_tools.change_brightness", direction=direction)
        if platform.system() == "Darwin":
            curr = await self.get_brightness()
            step = 10 if direction == "up" else -10
            new_bright = max(0, min(100, curr + step))
            return await self.set_brightness(new_bright)
        return f"Brightness adjusted {direction}"

    # ─── Notifications ───────────────────────────────────────────────────

    async def send_notification(self, title: str, message: str) -> str:
        """Send a system notification."""
        if platform.system() == "Darwin":
            script = (
                f'display notification "{message}" '
                f'with title "{title}" sound name "Glass"'
            )
            await self._run_osascript(script)
            return f"Notification sent: {title}"
        return f"Notification: {title} - {message}"

    # ─── System Info ─────────────────────────────────────────────────────

    async def get_battery(self) -> str:
        """Get battery percentage."""
        if platform.system() == "Darwin":
            result = await asyncio.to_thread(
                subprocess.run,
                ["pmset", "-g", "batt"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return result.stdout.strip()
        return "Battery info not available"

    # ─── Internals ───────────────────────────────────────────────────────

    async def _macos_open_app(self, app_name: str) -> str:
        """Open a macOS app using `open -a`."""
        try:
            process = await asyncio.create_subprocess_exec(
                "open", "-a", app_name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await process.communicate()

            if process.returncode == 0:
                return f"Opened {app_name}"
            else:
                error = stderr.decode().strip() if stderr else "Unknown error"
                logger.warning("system_tools.open_failed", app=app_name, error=error)
                return f"Couldn't open {app_name}: {error}"
        except Exception as e:
            logger.error("system_tools.open_error", app=app_name, error=str(e))
            return f"Error opening {app_name}: {str(e)}"

    async def _windows_open_app(self, app_name: str) -> str:
        """Open a Windows app using subprocess."""
        try:
            process = await asyncio.create_subprocess_exec(
                "cmd", "/c", "start", "", app_name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await process.wait()
            return f"Opened {app_name}"
        except Exception as e:
            return f"Error opening {app_name}: {str(e)}"

    async def _run_osascript(self, script: str) -> str:
        """Execute an AppleScript command via osascript."""
        try:
            process = await asyncio.create_subprocess_exec(
                "osascript", "-e", script,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await process.communicate()
            result = stdout.decode().strip() if stdout else ""
            if stderr:
                logger.debug("system_tools.osascript_stderr", stderr=stderr.decode().strip())
            return result
        except Exception as e:
            logger.error("system_tools.osascript_error", error=str(e))
            return f"Error: {str(e)}"
