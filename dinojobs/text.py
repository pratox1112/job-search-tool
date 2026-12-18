"""Text helpers: HTML to plain text, and normalized keys for dedupe."""

from __future__ import annotations

import html
import re
import unicodedata

_SCRIPT = re.compile(r"<\s*(script|style)\b.*?<\s*/\s*\1\s*>", re.I | re.S)
_LI = re.compile(r"<\s*li\b[^>]*>", re.I)
_BLOCK = re.compile(r"<\s*/?\s*(br|p|div|ul|ol|li|h[1-6]|tr|table|section|blockquote)\b[^>]*>", re.I)
_TAG = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"[ \t\r\f\v]+")


def html_to_text(value: str | None) -> str:
    """Convert (possibly entity-escaped) HTML to readable plain text with line breaks.

    Greenhouse sends its content entity-escaped ("&lt;p&gt;..."), so we unescape first,
    strip tags, then unescape again for entities that were inside the escaped markup.
    """
    if not value:
        return ""
    s = html.unescape(value)
    s = _SCRIPT.sub(" ", s)
    s = _LI.sub("\n• ", s)
    s = _BLOCK.sub("\n", s)
    s = _TAG.sub("", s)
    s = html.unescape(s).replace("\xa0", " ")
    out: list[str] = []
    for line in s.split("\n"):
        line = _SPACES.sub(" ", line).strip()
        if line:
            out.append(line)
        elif out and out[-1] != "":
            out.append("")
    return "\n".join(out).strip()


_SUFFIX_JUNK = re.compile(r"[^a-z0-9]+")


def norm_key(value: str | None) -> str:
    """Lowercase, accent-free, punctuation-free key: 'Acme Robotics, Inc.' -> 'acme robotics inc'."""
    if not value:
        return ""
    s = unicodedata.normalize("NFKD", value)
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower().replace("&", " and ")
    return _SUFFIX_JUNK.sub(" ", s).strip()
