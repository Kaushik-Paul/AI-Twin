import asyncio
import base64
import io
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Optional

import httpx
from pypdf import PdfReader

from .constants import (
    RESUME_CACHE_TTL_SECONDS,
    RESUME_FETCH_TIMEOUT_SECONDS,
    RESUME_URL,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

base_dir = os.path.dirname(os.path.abspath(__file__))
data_dir = os.path.normpath(os.path.join(base_dir, "..", "data"))


@dataclass(frozen=True)
class _ResumeSnapshot:
    pdf_base64: str
    text: str
    fetched_at: float


_resume_cache: Optional[_ResumeSnapshot] = None
_async_http_client: Optional[httpx.AsyncClient] = None
_async_http_client_loop: Optional[asyncio.AbstractEventLoop] = None


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    parts = []
    for page in reader.pages:
        text = page.extract_text()
        if text:
            parts.append(text)
    return "".join(parts) or "Resume not available"


def _build_snapshot(pdf_bytes: bytes) -> _ResumeSnapshot:
    return _ResumeSnapshot(
        pdf_base64=base64.b64encode(pdf_bytes).decode("utf-8"),
        text=_extract_pdf_text(pdf_bytes),
        fetched_at=time.monotonic(),
    )


def _is_cache_fresh(snapshot: Optional[_ResumeSnapshot]) -> bool:
    if snapshot is None:
        return False
    return (time.monotonic() - snapshot.fetched_at) < RESUME_CACHE_TTL_SECONDS


def _get_async_http_client() -> httpx.AsyncClient:
    global _async_http_client, _async_http_client_loop
    loop = asyncio.get_running_loop()
    if (
        _async_http_client is None
        or _async_http_client.is_closed
        or _async_http_client_loop is not loop
    ):
        _async_http_client = httpx.AsyncClient(
            timeout=RESUME_FETCH_TIMEOUT_SECONDS,
            follow_redirects=True,
        )
        _async_http_client_loop = loop
    return _async_http_client


def _refresh_resume_sync() -> _ResumeSnapshot:
    global _resume_cache
    if _is_cache_fresh(_resume_cache):
        return _resume_cache

    try:
        response = httpx.get(
            RESUME_URL,
            timeout=RESUME_FETCH_TIMEOUT_SECONDS,
            follow_redirects=True,
        )
        response.raise_for_status()
        _resume_cache = _build_snapshot(response.content)
        logger.info("Refreshed resume cache from GCS (%d bytes)", len(response.content))
        return _resume_cache
    except Exception as exc:
        if _resume_cache is not None:
            logger.warning("Failed to refresh resume from GCS; serving stale cache: %s", exc)
            return _resume_cache
        raise


async def _refresh_resume_async() -> _ResumeSnapshot:
    global _resume_cache
    if _is_cache_fresh(_resume_cache):
        return _resume_cache

    try:
        client = _get_async_http_client()
        response = await client.get(RESUME_URL)
        response.raise_for_status()
        _resume_cache = _build_snapshot(response.content)
        logger.info("Refreshed resume cache from GCS (%d bytes)", len(response.content))
        return _resume_cache
    except Exception as exc:
        if _resume_cache is not None:
            logger.warning("Failed to refresh resume from GCS; serving stale cache: %s", exc)
            return _resume_cache
        raise


def get_resume_text() -> str:
    """Return cached resume text fetched from GCS (1-hour TTL)."""
    try:
        return _refresh_resume_sync().text
    except Exception as exc:
        logger.error("Failed to fetch resume text from GCS: %s", exc)
        return "Resume not available"


async def get_resume_text_async() -> str:
    """Async variant of get_resume_text sharing the same 1-hour GCS cache."""
    try:
        return (await _refresh_resume_async()).text
    except Exception as exc:
        logger.error("Failed to fetch resume text from GCS: %s", exc)
        return "Resume not available"


async def get_resume_base64() -> str:
    """Return cached base64-encoded resume PDF fetched from GCS (1-hour TTL)."""
    return (await _refresh_resume_async()).pdf_base64


# Read Linkedin PDF
try:
    linkedin_path = os.path.join(data_dir, "linkedin.pdf")
    reader = PdfReader(linkedin_path)
    linkedin = ""
    for page in reader.pages:
        text = page.extract_text()
        if text:
            linkedin += text
except FileNotFoundError:
    linkedin = "linkedin profile not available"

# Read other data files
with open(os.path.join(data_dir, "summary.txt"), "r", encoding="utf-8") as f:
    summary = f.read()

with open(os.path.join(data_dir, "style.txt"), "r", encoding="utf-8") as f:
    style = f.read()

with open(os.path.join(data_dir, "facts.json"), "r", encoding="utf-8") as f:
    facts = json.load(f)
