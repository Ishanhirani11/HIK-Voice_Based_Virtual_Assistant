"""
HIK AI — Search Tools

Internet search capability using DuckDuckGo (no API key required).
Provides both a lightweight HTTP search (no browser needed) and
a browser-backed search for richer results.
"""

import asyncio
import urllib.parse
import structlog
from typing import Optional

logger = structlog.get_logger(__name__)


class SearchTools:
    """
    Web search tools. Uses DuckDuckGo for free, API-key-free searching.
    """

    async def quick_search(self, query: str, max_results: int = 5) -> list[dict]:
        """
        Lightweight web search using DuckDuckGo Instant Answer API.
        Zero RAM cost — just an HTTP request.

        Args:
            query: Search query.
            max_results: Max results to return.

        Returns:
            List of dicts with 'title', 'url', 'snippet'.
        """
        try:
            import urllib.request
            import json

            encoded_query = urllib.parse.quote_plus(query)
            url = f"https://api.duckduckgo.com/?q={encoded_query}&format=json&no_html=1&skip_disambig=1"

            def _fetch():
                import ssl
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE

                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "HIK-AI/1.0"},
                )
                with urllib.request.urlopen(req, timeout=10, context=ctx) as response:
                    return json.loads(response.read().decode())

            data = await asyncio.to_thread(_fetch)

            results = []

            # Abstract (direct answer)
            if data.get("Abstract"):
                results.append({
                    "title": data.get("Heading", "Direct Answer"),
                    "url": data.get("AbstractURL", ""),
                    "snippet": data["Abstract"],
                    "source": "instant_answer",
                })

            # Related topics
            for topic in data.get("RelatedTopics", [])[:max_results]:
                if isinstance(topic, dict) and "Text" in topic:
                    results.append({
                        "title": topic.get("Text", "")[:80],
                        "url": topic.get("FirstURL", ""),
                        "snippet": topic.get("Text", ""),
                        "source": "related",
                    })

            logger.info("search.quick", query=query[:40], results=len(results))
            return results[:max_results]

        except Exception as e:
            logger.error("search.quick_error", query=query[:40], error=str(e))
            return [{"title": "Search failed", "url": "", "snippet": str(e)}]

    async def format_results_for_llm(self, results: list[dict]) -> str:
        """
        Format search results into a string suitable for LLM context.
        """
        if not results:
            return "No search results found."

        formatted = []
        for i, r in enumerate(results, 1):
            formatted.append(
                f"{i}. {r['title']}\n"
                f"   URL: {r['url']}\n"
                f"   {r['snippet']}"
            )

        return "\n\n".join(formatted)
