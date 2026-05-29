"""
HIK AI — Browser Automation

Playwright-based browser control for web search, scraping, and interaction.
Designed to be loaded on-demand and unloaded after use to free ~500MB+ RAM.
"""

import asyncio
import structlog
from typing import Optional

logger = structlog.get_logger(__name__)

# Lazy-loaded browser instance
_browser = None
_playwright = None


class BrowserAutomation:
    """
    Headless browser automation using Playwright.

    IMPORTANT: This module consumes ~500MB-1GB RAM when active.
    The ResourceManager should unload the LLM before launching this.
    """

    def __init__(self, resource_manager=None) -> None:
        self._resource_manager = resource_manager
        self._page = None

    async def _ensure_browser(self) -> None:
        """Lazy-launch the browser, freeing RAM first if needed."""
        global _browser, _playwright

        if _browser is not None:
            return

        # Ask resource manager to free RAM before launching Chromium
        if self._resource_manager:
            await self._resource_manager.prepare_for_heavy_task("browser_automation")

        try:
            from playwright.async_api import async_playwright

            _playwright = await async_playwright().start()
            _browser = await _playwright.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                    "--disable-extensions",
                    "--single-process",       # Reduce memory footprint
                    "--no-zygote",
                ],
            )
            logger.info("browser.launched")
        except Exception as e:
            logger.error("browser.launch_failed", error=str(e))
            raise

    async def close(self) -> None:
        """Close the browser and free RAM."""
        global _browser, _playwright

        if _browser:
            await _browser.close()
            _browser = None
        if _playwright:
            await _playwright.stop()
            _playwright = None

        self._page = None
        logger.info("browser.closed")

    # ─── Web Search ──────────────────────────────────────────────────────

    async def web_search(self, query: str) -> list[dict]:
        """
        Search the web using DuckDuckGo (no API key needed).

        Returns:
            List of dicts with 'title', 'url', 'snippet'.
        """
        await self._ensure_browser()

        try:
            page = await _browser.new_page()

            # Use DuckDuckGo HTML (lightweight, no JS required)
            search_url = f"https://html.duckduckgo.com/html/?q={query}"
            await page.goto(search_url, timeout=15000)

            # Extract results
            results = []
            result_elements = await page.query_selector_all(".result")

            for element in result_elements[:5]:  # Top 5 results
                title_el = await element.query_selector(".result__title a")
                snippet_el = await element.query_selector(".result__snippet")

                if title_el:
                    title = await title_el.inner_text()
                    url = await title_el.get_attribute("href") or ""
                    snippet = ""
                    if snippet_el:
                        snippet = await snippet_el.inner_text()

                    results.append({
                        "title": title.strip(),
                        "url": url.strip(),
                        "snippet": snippet.strip(),
                    })

            await page.close()
            logger.info("browser.search_complete", query=query[:40], results=len(results))
            return results

        except Exception as e:
            logger.error("browser.search_error", query=query[:40], error=str(e))
            return []

    # ─── Page Scraping ───────────────────────────────────────────────────

    async def get_page_text(self, url: str, max_chars: int = 3000) -> str:
        """
        Navigate to a URL and extract the main text content.

        Args:
            url: The URL to scrape.
            max_chars: Maximum characters to return (keep it small for LLM context).

        Returns:
            Extracted text content.
        """
        await self._ensure_browser()

        try:
            page = await _browser.new_page()
            await page.goto(url, timeout=15000, wait_until="domcontentloaded")

            # Extract text from body
            text = await page.inner_text("body")

            # Clean up whitespace
            lines = [line.strip() for line in text.split("\n") if line.strip()]
            clean_text = "\n".join(lines)

            # Truncate
            if len(clean_text) > max_chars:
                clean_text = clean_text[:max_chars] + "..."

            await page.close()
            logger.info("browser.scraped", url=url[:60], chars=len(clean_text))
            return clean_text

        except Exception as e:
            logger.error("browser.scrape_error", url=url[:60], error=str(e))
            return f"Error loading page: {str(e)}"

    # ─── Open URL in Real Browser ────────────────────────────────────────

    @staticmethod
    async def open_url_in_browser(url: str) -> str:
        """Open a URL in the user's default browser (not headless)."""
        import platform as plat

        if plat.system() == "Darwin":
            process = await asyncio.create_subprocess_exec(
                "open", url,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await process.wait()
            return f"Opened {url} in browser"
        elif plat.system() == "Windows":
            process = await asyncio.create_subprocess_exec(
                "cmd", "/c", "start", "", url,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await process.wait()
            return f"Opened {url} in browser"
        return f"Cannot open URL on this platform"

    @property
    def is_active(self) -> bool:
        """Check if the browser is currently running."""
        return _browser is not None
