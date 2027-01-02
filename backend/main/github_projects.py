import logging
import re
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

import httpx

from .constants import (
    GITHUB_CACHE_TTL_SECONDS,
    GITHUB_HIDDEN_REPOS,
    GITHUB_REPOS_URL,
    GITHUB_TIMEOUT_SECONDS,
    PROJECTS_PAGE_URL,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_URL = re.compile(r"https?://[^\s)\]>|\"'`*]+")
_OWN_PAGES = re.compile(
    r"^(?:(?:www|projects)\.)?kaushikpaul\.(?:co\.in|pp\.ua)/.|^github\.com/kaushik-paul/.", re.IGNORECASE
)

_cache: Optional[str] = None
_cached_at = 0.0


def format_projects(repos: List[Dict[str, Any]]) -> str:
    """Own repos with a description and a live demo, which leaves out forks and practice code."""
    lines = []
    for repo in repos:
        if repo.get("fork") or repo.get("archived") or repo.get("name") in GITHUB_HIDDEN_REPOS:
            continue
        if not repo.get("description") or not repo.get("homepage"):
            continue
        lines.append(
            f"- {repo['name']} ({repo.get('language') or 'mixed'}, updated {repo['pushed_at'][:10]}): "
            f"{repo['description'].strip()} Demo: {repo['homepage']} Code: {repo['html_url']}"
        )
    return "\n".join(lines)


async def get_projects() -> str:
    """Return the project list, most recently updated first (1-hour cache, stale on failure)."""
    global _cache, _cached_at
    if _cache and time.monotonic() - _cached_at < GITHUB_CACHE_TTL_SECONDS:
        return _cache
    try:
        async with httpx.AsyncClient(timeout=GITHUB_TIMEOUT_SECONDS) as client:
            response = await client.get(
                GITHUB_REPOS_URL, headers={"Accept": "application/vnd.github+json"}
            )
        response.raise_for_status()
        projects = format_projects(response.json())
        if not projects:
            raise RuntimeError("GitHub returned no projects to show")
    except Exception as exc:
        if _cache:
            logger.warning("GitHub refresh failed; serving stale projects: %s", exc)
            return _cache
        raise
    _cache, _cached_at = projects, time.monotonic()
    return projects


async def warm_projects() -> None:
    try:
        await get_projects()
    except Exception as exc:
        logger.warning("Could not preload GitHub projects: %s", exc)


def repair_project_links(reply: str) -> str:
    """Models sometimes garble a URL they copy, so match project links to the real list."""
    if not _cache:
        return reply
    known = _URL.findall(_cache)
    exact = {url.rstrip("/").lower() for url in known}

    def last_segment(url: str) -> str:
        return urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].lower()

    def repair(match: re.Match) -> str:
        url = match.group().rstrip(".,;:!?")
        trailing = match.group()[len(url):]
        parts = urlsplit(url)
        if not _OWN_PAGES.match(parts.netloc + parts.path) or url.rstrip("/").lower() in exact:
            return match.group()
        is_code = parts.netloc.lower() == "github.com"
        for candidate in known:
            same_kind = (urlsplit(candidate).netloc == "github.com") == is_code
            if same_kind and last_segment(candidate) == last_segment(url):
                return candidate + trailing
        # A GitHub link may be a real repo that is simply not listed.
        return match.group() if is_code else PROJECTS_PAGE_URL + trailing

    return _URL.sub(repair, reply)
