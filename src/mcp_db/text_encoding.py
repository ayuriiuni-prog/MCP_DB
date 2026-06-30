from __future__ import annotations

from pathlib import Path

# Order after BOM detection
_FALLBACK_ENCODINGS = ("utf-8", "cp1251", "latin-1")


def decode_bytes(data: bytes, encoding: str = "auto") -> str:
    """Decode SQL text from bytes (fixtures, ODBC sources).

    Supports UTF-16 (SSMS default), UTF-8, Windows-1251.
    """
    if encoding and encoding.lower() not in ("auto", ""):
        return data.decode(encoding)

    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16")
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig")

    # UTF-16 without BOM (heuristic: null bytes in ASCII positions)
    if len(data) >= 4 and data[1] == 0 and data[3] == 0:
        try:
            return data.decode("utf-16-le")
        except UnicodeDecodeError:
            pass

    for enc in _FALLBACK_ENCODINGS:
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue

    return data.decode("cp1251", errors="replace")


def read_sql_file(path: Path, encoding: str = "auto") -> str:
    return decode_bytes(path.read_bytes(), encoding)


def ensure_text(value: str | bytes | None, encoding: str = "auto") -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return decode_bytes(value, encoding)
    return value
