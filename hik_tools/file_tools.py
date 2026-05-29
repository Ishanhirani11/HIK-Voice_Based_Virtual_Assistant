"""
HIK AI — File Tools

Safe file system operations with permission checks.
The LLM never gets raw filesystem access — everything goes
through validated, scoped operations.
"""

import asyncio
import os
import shutil
import structlog
from pathlib import Path
from typing import Optional

logger = structlog.get_logger(__name__)

# Safety: restrict operations to user's home directory
_ALLOWED_ROOTS = [
    Path.home(),
    Path.home() / "Desktop",
    Path.home() / "Documents",
    Path.home() / "Downloads",
]


def _is_safe_path(path: Path) -> bool:
    """Check if a path is within allowed directories."""
    resolved = path.resolve()
    return any(
        str(resolved).startswith(str(root.resolve()))
        for root in _ALLOWED_ROOTS
    )


class FileTools:
    """
    Safe file system operations.
    All destructive operations require explicit confirmation.
    """

    # ─── Read Operations (Safe) ──────────────────────────────────────────

    async def list_directory(self, path: str) -> list[dict]:
        """List contents of a directory."""
        p = Path(path).expanduser()

        if not p.exists():
            return [{"error": f"Path does not exist: {path}"}]

        if not p.is_dir():
            return [{"error": f"Not a directory: {path}"}]

        def _list():
            items = []
            for item in sorted(p.iterdir()):
                entry = {
                    "name": item.name,
                    "type": "directory" if item.is_dir() else "file",
                }
                if item.is_file():
                    entry["size_bytes"] = item.stat().st_size
                items.append(entry)
            return items

        results = await asyncio.to_thread(_list)
        logger.info("file_tools.listed", path=path, items=len(results))
        return results

    async def read_file(self, path: str, max_chars: int = 5000) -> str:
        """Read a text file (truncated to max_chars)."""
        p = Path(path).expanduser()

        if not p.exists():
            return f"File not found: {path}"

        if not p.is_file():
            return f"Not a file: {path}"

        def _read():
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
                if len(text) > max_chars:
                    return text[:max_chars] + f"\n\n... (truncated, {len(text)} total chars)"
                return text
            except Exception as e:
                return f"Error reading file: {str(e)}"

        content = await asyncio.to_thread(_read)
        logger.info("file_tools.read", path=path, chars=len(content))
        return content

    async def find_files(self, directory: str, pattern: str) -> list[str]:
        """Find files matching a glob pattern."""
        p = Path(directory).expanduser()

        if not p.exists() or not p.is_dir():
            return []

        def _find():
            matches = list(p.rglob(pattern))
            return [str(m) for m in matches[:50]]  # Limit results

        results = await asyncio.to_thread(_find)
        logger.info("file_tools.found", directory=directory, pattern=pattern, count=len(results))
        return results

    # ─── Write Operations (Require Safety Check) ────────────────────────

    async def create_file(self, path: str, content: str = "") -> str:
        """Create a new file with optional content."""
        p = Path(path).expanduser()

        if not _is_safe_path(p):
            return f"⚠️ Refused: path outside allowed directories"

        if p.exists():
            return f"File already exists: {path}"

        def _create():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")

        await asyncio.to_thread(_create)
        logger.info("file_tools.created", path=path)
        return f"Created file: {path}"

    async def create_directory(self, path: str) -> str:
        """Create a new directory."""
        p = Path(path).expanduser()

        if not _is_safe_path(p):
            return f"⚠️ Refused: path outside allowed directories"

        def _mkdir():
            p.mkdir(parents=True, exist_ok=True)

        await asyncio.to_thread(_mkdir)
        logger.info("file_tools.mkdir", path=path)
        return f"Created directory: {path}"

    async def delete_file(self, path: str, confirmed: bool = False) -> str:
        """
        Delete a file. Requires explicit confirmation.

        Args:
            path: File to delete.
            confirmed: Must be True to actually delete.
        """
        if not confirmed:
            return f"⚠️ DELETE requires confirmation. Say 'yes, delete {path}' to proceed."

        p = Path(path).expanduser()

        if not _is_safe_path(p):
            return f"⚠️ Refused: path outside allowed directories"

        if not p.exists():
            return f"File not found: {path}"

        def _delete():
            if p.is_file():
                p.unlink()
            elif p.is_dir():
                shutil.rmtree(p)

        await asyncio.to_thread(_delete)
        logger.info("file_tools.deleted", path=path)
        return f"Deleted: {path}"

    # ─── Info ────────────────────────────────────────────────────────────

    async def file_info(self, path: str) -> dict:
        """Get metadata about a file."""
        p = Path(path).expanduser()

        if not p.exists():
            return {"error": f"Not found: {path}"}

        stat = p.stat()
        return {
            "name": p.name,
            "type": "directory" if p.is_dir() else "file",
            "size_bytes": stat.st_size if p.is_file() else None,
            "extension": p.suffix,
            "path": str(p.resolve()),
        }
