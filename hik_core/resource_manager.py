"""
HIK AI — Resource Manager

The RAM watchdog. Monitors system memory and aggressively unloads
idle models to prevent swap pressure on the 8GB M1.

This is the MOST CRITICAL module for performance.
"""

import asyncio
import subprocess
import platform
import structlog
from typing import Optional

logger = structlog.get_logger(__name__)


class ResourceManager:
    """
    Manages RAM pressure by tracking loaded resources and
    forcefully unloading them when thresholds are crossed.
    """

    def __init__(
        self,
        ollama_host: str = "http://localhost:11434",
        ram_warning_mb: int = 6000,
        ram_critical_mb: int = 7000,
        check_interval: int = 30,
    ) -> None:
        self._ollama_host = ollama_host
        self._ram_warning_mb = ram_warning_mb
        self._ram_critical_mb = ram_critical_mb
        self._check_interval = check_interval
        self._loaded_resources: dict[str, bool] = {}
        self._monitoring = False
        self._monitor_task: Optional[asyncio.Task] = None

    # ─── RAM Measurement ─────────────────────────────────────────────────

    def get_ram_usage_mb(self) -> float:
        """Get current system RAM usage in MB (cross-platform)."""
        try:
            if platform.system() == "Darwin":
                # macOS: use vm_stat
                result = subprocess.run(
                    ["vm_stat"], capture_output=True, text=True, timeout=5
                )
                lines = result.stdout.strip().split("\n")
                # Parse page size
                page_size = 16384  # default for Apple Silicon
                active = 0
                wired = 0
                compressed = 0
                for line in lines:
                    if "page size" in line:
                        parts = line.split()
                        page_size = int(parts[-2])
                    elif "Pages active" in line:
                        active = int(line.split(":")[1].strip().rstrip("."))
                    elif "Pages wired" in line:
                        wired = int(line.split(":")[1].strip().rstrip("."))
                    elif "Pages occupied by compressor" in line:
                        compressed = int(line.split(":")[1].strip().rstrip("."))

                used_bytes = (active + wired + compressed) * page_size
                return used_bytes / (1024 * 1024)

            elif platform.system() == "Windows":
                import ctypes
                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]
                stat = MEMORYSTATUSEX()
                stat.dwLength = ctypes.sizeof(stat)
                ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
                used = stat.ullTotalPhys - stat.ullAvailPhys
                return used / (1024 * 1024)
            else:
                return 0.0
        except Exception as e:
            logger.warning("resource_manager.ram_check_failed", error=str(e))
            return 0.0

    # ─── Ollama Model Control ────────────────────────────────────────────

    async def unload_ollama_model(self, model_name: str) -> bool:
        """
        Force Ollama to unload a model from RAM by sending a
        request with keep_alive=0.
        """
        try:
            import ollama as ollama_client

            # Sending a dummy request with keep_alive=0 forces unload
            await asyncio.to_thread(
                ollama_client.generate,
                model=model_name,
                prompt="",
                keep_alive=0,
            )
            self._loaded_resources.pop(model_name, None)
            logger.info("resource_manager.model_unloaded", model=model_name)
            return True
        except Exception as e:
            logger.warning("resource_manager.unload_failed", model=model_name, error=str(e))
            return False

    def register_resource(self, name: str) -> None:
        """Mark a resource as actively loaded."""
        self._loaded_resources[name] = True
        logger.debug("resource_manager.registered", resource=name)

    def deregister_resource(self, name: str) -> None:
        """Mark a resource as unloaded."""
        self._loaded_resources.pop(name, None)
        logger.debug("resource_manager.deregistered", resource=name)

    # ─── Pressure Response ───────────────────────────────────────────────

    async def check_and_respond(self) -> None:
        """Check RAM and take action if thresholds are crossed."""
        ram_mb = self.get_ram_usage_mb()

        if ram_mb >= self._ram_critical_mb:
            logger.warning(
                "resource_manager.CRITICAL_RAM",
                used_mb=round(ram_mb),
                threshold_mb=self._ram_critical_mb,
            )
            # Emergency: unload ALL registered Ollama models
            for resource in list(self._loaded_resources.keys()):
                await self.unload_ollama_model(resource)

        elif ram_mb >= self._ram_warning_mb:
            logger.info(
                "resource_manager.high_ram",
                used_mb=round(ram_mb),
                threshold_mb=self._ram_warning_mb,
            )

    # ─── Background Monitor ─────────────────────────────────────────────

    async def start_monitoring(self) -> None:
        """Start the background RAM monitoring loop."""
        if self._monitoring:
            return
        self._monitoring = True
        self._monitor_task = asyncio.create_task(self._monitor_loop())
        logger.info("resource_manager.monitoring_started")

    async def stop_monitoring(self) -> None:
        """Stop the background monitor."""
        self._monitoring = False
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
        logger.info("resource_manager.monitoring_stopped")

    async def _monitor_loop(self) -> None:
        """Periodic RAM check loop."""
        while self._monitoring:
            await self.check_and_respond()
            await asyncio.sleep(self._check_interval)

    # ─── Pre-Task Preparation ────────────────────────────────────────────

    async def prepare_for_heavy_task(self, task_type: str) -> None:
        """
        Called before launching RAM-heavy operations like browser automation.
        Proactively frees memory.
        """
        logger.info("resource_manager.preparing", task=task_type)

        if task_type == "browser_automation":
            # Unload LLM before launching Playwright/Chromium
            for resource in list(self._loaded_resources.keys()):
                await self.unload_ollama_model(resource)

        elif task_type == "advanced_reasoning":
            # Unload lightweight model, load the heavy one
            pass

    def get_status(self) -> dict:
        """Return current resource state for debugging."""
        return {
            "ram_usage_mb": round(self.get_ram_usage_mb()),
            "loaded_resources": list(self._loaded_resources.keys()),
            "monitoring": self._monitoring,
        }
