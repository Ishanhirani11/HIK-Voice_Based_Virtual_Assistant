"""
HIK AI — Planner Agent

Decomposes complex user requests into multi-step JSON plans.
Uses the local LLM to reason about what tools to call and in what order.

This is what makes HIK an *agent* instead of a chatbot.
"""

import asyncio
import json
import re
import structlog
from typing import Optional
from dataclasses import dataclass, field

from hik_core.config import config

logger = structlog.get_logger(__name__)


@dataclass
class PlanStep:
    """A single step in an execution plan."""
    step_number: int
    action: str          # e.g., "search", "summarize", "open_app", "save_file"
    tool: str            # e.g., "search_tools", "reasoning_agent", "file_tools"
    input_text: str      # What to feed to the tool
    depends_on: Optional[int] = None  # Step number this depends on
    output: Optional[str] = None      # Filled after execution
    status: str = "pending"           # pending | running | done | failed


@dataclass
class ExecutionPlan:
    """A complete multi-step execution plan."""
    goal: str
    steps: list[PlanStep] = field(default_factory=list)
    status: str = "pending"  # pending | running | done | failed

    def to_dict(self) -> dict:
        return {
            "goal": self.goal,
            "status": self.status,
            "steps": [
                {
                    "step": s.step_number,
                    "action": s.action,
                    "tool": s.tool,
                    "input": s.input_text,
                    "depends_on": s.depends_on,
                    "status": s.status,
                }
                for s in self.steps
            ],
        }


PLANNER_SYSTEM_PROMPT = """You are a task planner for an AI assistant called HIK.

Your job is to decompose a user request into a step-by-step plan.

You have access to these tools:
- search_tools: Search the internet via DuckDuckGo
- browser_tools: Open URLs, scrape web pages
- file_tools: Create, read, find, delete files
- system_tools: Open/close apps, volume, notifications
- desktop_tools: Clipboard, screenshots, keyboard
- reasoning: Think, analyze, summarize text

For each step, output a JSON array. Each step must have:
- "step": step number (integer)
- "action": what to do (string, e.g. "search", "summarize", "save_file", "open_app")
- "tool": which tool to use (string, one of the tools listed above)
- "input": what to pass to the tool (string)
- "depends_on": step number this depends on, or null

RESPOND WITH ONLY THE JSON ARRAY. No markdown, no explanation.

Example for "Find the weather in Tokyo and save it to a file":
[
  {"step": 1, "action": "search", "tool": "search_tools", "input": "current weather in Tokyo", "depends_on": null},
  {"step": 2, "action": "summarize", "tool": "reasoning", "input": "Summarize the weather search results into a short paragraph", "depends_on": 1},
  {"step": 3, "action": "save_file", "tool": "file_tools", "input": "Save the summary to ~/Desktop/tokyo_weather.txt", "depends_on": 2}
]"""


class PlannerAgent:
    """
    Takes a complex user request and produces a structured ExecutionPlan
    by querying the local LLM.
    """

    def __init__(self, model: Optional[str] = None) -> None:
        self._model = model or config.llm.primary_model

    async def create_plan(self, user_request: str) -> ExecutionPlan:
        """
        Generate a multi-step plan from a user request.

        Args:
            user_request: The complex task description.

        Returns:
            An ExecutionPlan with ordered steps.
        """
        logger.info("planner.creating_plan", request=user_request[:80])

        try:
            import ollama as ollama_client

            response = await asyncio.to_thread(
                ollama_client.chat,
                model=self._model,
                messages=[
                    {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
                    {"role": "user", "content": user_request},
                ],
                options={
                    "temperature": 0.2,      # Low temp for structured output
                    "num_predict": 512,
                },
            )

            raw_text = response.get("message", {}).get("content", "")
            logger.debug("planner.raw_response", text=raw_text[:300])

            # Parse the JSON plan
            plan = self._parse_plan(user_request, raw_text)
            logger.info(
                "planner.plan_created",
                goal=user_request[:60],
                steps=len(plan.steps),
            )
            return plan

        except Exception as e:
            logger.error("planner.error", error=str(e))
            # Fallback: create a single-step plan
            return self._fallback_plan(user_request)

    def _parse_plan(self, goal: str, raw_text: str) -> ExecutionPlan:
        """Parse the LLM's JSON response into an ExecutionPlan."""
        plan = ExecutionPlan(goal=goal)

        # Try to extract JSON from the response
        json_str = self._extract_json(raw_text)

        if json_str:
            try:
                steps_data = json.loads(json_str)
                if isinstance(steps_data, list):
                    for step_data in steps_data:
                        step = PlanStep(
                            step_number=step_data.get("step", len(plan.steps) + 1),
                            action=step_data.get("action", "unknown"),
                            tool=step_data.get("tool", "reasoning"),
                            input_text=step_data.get("input", ""),
                            depends_on=step_data.get("depends_on"),
                        )
                        plan.steps.append(step)
                    return plan
            except json.JSONDecodeError:
                logger.warning("planner.json_parse_failed", text=raw_text[:100])

        # If JSON parsing failed, fall back
        return self._fallback_plan(goal)

    @staticmethod
    def _extract_json(text: str) -> Optional[str]:
        """Extract a JSON array from text that might contain markdown or extra content."""
        # Try to find JSON array in the text
        # Pattern 1: Direct JSON array
        match = re.search(r'\[[\s\S]*\]', text)
        if match:
            return match.group(0)

        # Pattern 2: JSON inside code block
        match = re.search(r'```(?:json)?\s*(\[[\s\S]*?\])\s*```', text)
        if match:
            return match.group(1)

        return None

    @staticmethod
    def _fallback_plan(goal: str) -> ExecutionPlan:
        """Create a simple single-step fallback plan."""
        plan = ExecutionPlan(goal=goal)
        plan.steps.append(
            PlanStep(
                step_number=1,
                action="respond",
                tool="reasoning",
                input_text=goal,
            )
        )
        return plan
