"""Handle Telegram attachments: save incoming, send outgoing."""

import re
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import structlog
from telegram import Audio, Document, PhotoSize, Voice

logger = structlog.get_logger()

# Persistent tmp directory for attachments (survives across calls)
_ATTACHMENTS_DIR: Optional[Path] = None


def _get_attachments_dir() -> Path:
    """Get or create the shared temporary attachments directory."""
    global _ATTACHMENTS_DIR
    if _ATTACHMENTS_DIR is None or not _ATTACHMENTS_DIR.exists():
        _ATTACHMENTS_DIR = Path(tempfile.mkdtemp(prefix="claude_attachments_"))
        logger.info("Created attachments dir", path=str(_ATTACHMENTS_DIR))
    return _ATTACHMENTS_DIR


async def save_photo(photo: PhotoSize) -> Path:
    """Download a Telegram photo to a temp directory.

    Returns the absolute path to the saved file.
    """
    file = await photo.get_file()
    image_bytes = await file.download_as_bytearray()

    ext = _detect_image_ext(image_bytes)
    filename = f"photo_{uuid.uuid4().hex[:8]}{ext}"

    return _write_attachment(filename, image_bytes)


async def save_voice(voice: Voice) -> Path:
    """Download a Telegram voice message to a temp directory.

    Returns the absolute path to the saved file.
    """
    file = await voice.get_file()
    audio_bytes = await file.download_as_bytearray()

    filename = f"voice_{uuid.uuid4().hex[:8]}.ogg"
    return _write_attachment(filename, audio_bytes)


async def save_audio(audio: Audio) -> Path:
    """Download a Telegram audio file to a temp directory.

    Returns the absolute path to the saved file.
    """
    file = await audio.get_file()
    audio_bytes = await file.download_as_bytearray()

    filename = audio.file_name or f"audio_{uuid.uuid4().hex[:8]}.mp3"
    return _write_attachment(filename, audio_bytes)


async def save_document(document: Document) -> Path:
    """Download a Telegram document to a temp directory.

    Returns the absolute path to the saved file.
    """
    file = await document.get_file()
    file_bytes = await file.download_as_bytearray()

    # Preserve original filename when available
    filename = document.file_name or f"file_{uuid.uuid4().hex[:8]}"

    return _write_attachment(filename, file_bytes)


def build_prompt(
    attachments: List[Path],
    caption: Optional[str] = None,
) -> str:
    """Build a prompt with an [Attachments] header followed by the user text."""
    lines = ["[Attachments]"]
    for path in attachments:
        lines.append(f"- {path}")
    lines.append("")  # blank line separator

    if caption:
        lines.append(caption)

    return "\n".join(lines)


def cleanup_attachments() -> int:
    """Remove all files in the attachments directory. Returns count removed."""
    attachments_dir = _get_attachments_dir()

    count = 0
    for f in attachments_dir.iterdir():
        if f.is_file():
            f.unlink()
            count += 1

    return count


# ---------------------------------------------------------------------------
# Outgoing files: extract [SendFile: path] from Claude's response
# ---------------------------------------------------------------------------

_SENDFILE_RE = re.compile(r"\[SendFile:\s*(.+?)\]")

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def extract_send_files(text: str) -> Tuple[str, List[Path]]:
    """Parse [SendFile: /path] tags from Claude's response.

    Returns (cleaned_text, list_of_paths). The tags are stripped from the text.
    Only existing files are returned.
    """
    paths: List[Path] = []
    for match in _SENDFILE_RE.finditer(text):
        p = Path(match.group(1).strip())
        if p.exists() and p.is_file():
            paths.append(p)
        else:
            logger.warning("SendFile path not found", path=str(p))

    cleaned = _SENDFILE_RE.sub("", text).strip()
    return cleaned, paths


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _write_attachment(filename: str, data: bytes) -> Path:
    """Write bytes to the temp attachments dir and return the absolute path."""
    attachments_dir = _get_attachments_dir()

    dest = attachments_dir / filename
    dest.write_bytes(data)

    logger.info("Saved attachment", path=str(dest), size=len(data))
    return dest


def _detect_image_ext(image_bytes: bytes) -> str:
    """Detect image extension from magic bytes."""
    if image_bytes.startswith(b"\x89PNG"):
        return ".png"
    elif image_bytes.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    elif image_bytes.startswith(b"GIF87a") or image_bytes.startswith(b"GIF89a"):
        return ".gif"
    elif image_bytes.startswith(b"RIFF") and b"WEBP" in image_bytes[:12]:
        return ".webp"
    return ".png"  # default fallback
