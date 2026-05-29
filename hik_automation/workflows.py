"""
HIK AI — Workflow Automation

Pre-built workflows for common multi-step tasks.
Each workflow coordinates multiple tools in sequence.
"""

import asyncio
import structlog
from typing import Optional

from hik_automation.browser_automation import BrowserAutomation
from hik_automation.desktop_control import DesktopControl
from hik_tools.search_tools import SearchTools

logger = structlog.get_logger(__name__)


class WorkflowManager:
    """
    Manages pre-defined multi-step workflows.
    Each workflow is a coordinated sequence of tool calls.
    """

    def __init__(self, resource_manager=None) -> None:
        self._browser = BrowserAutomation(resource_manager=resource_manager)
        self._desktop = DesktopControl()
        self._search = SearchTools()

    async def search_and_summarize(self, query: str) -> str:
        """
        Workflow: Search the web and return formatted results.

        Steps:
        1. Try quick HTTP search first (zero RAM)
        2. Fall back to browser search if needed
        3. Format results for voice output
        """
        logger.info("workflow.search_and_summarize", query=query[:40])

        # Step 1: Quick HTTP search
        results = await self._search.quick_search(query)

        if results and results[0].get("source") == "instant_answer":
            # Got a direct answer — return it
            return results[0]["snippet"]

        if results:
            # Format top results for voice
            top = results[:3]
            summaries = []
            for i, r in enumerate(top, 1):
                summaries.append(f"Result {i}: {r['title']}. {r['snippet'][:100]}")
            return ". ".join(summaries)

        # Step 2: Fall back to browser search (heavier)
        try:
            browser_results = await self._browser.web_search(query)
            if browser_results:
                top = browser_results[:3]
                summaries = []
                for i, r in enumerate(top, 1):
                    summaries.append(f"{r['title']}. {r['snippet'][:100]}")
                return ". ".join(summaries)
        except Exception as e:
            logger.error("workflow.browser_fallback_error", error=str(e))

        return f"I couldn't find results for: {query}"

    async def open_and_navigate(self, app_name: str, url: Optional[str] = None) -> str:
        """
        Workflow: Open an app and optionally navigate to a URL.
        """
        logger.info("workflow.open_and_navigate", app=app_name, url=url)

        # Open the app
        from hik_tools.system_tools import SystemTools
        tools = SystemTools()
        result = await tools.open_app(app_name)

        # If URL provided, open it in the browser
        if url:
            await asyncio.sleep(1)  # Wait for app to launch
            await BrowserAutomation.open_url_in_browser(url)
            result += f" and navigated to {url}"

        return result

    async def cleanup(self) -> None:
        """Close any open browser instances."""
        if self._browser.is_active:
            await self._browser.close()
