# -*- coding: utf-8 -*-
"""تهيئة ترميز إخراج الطرفية إلى UTF-8 (حماية من أعطال Windows).

On a Windows console ``stdout``/``stderr`` default to the legacy code
page (cp1252): printing the Arabic text and arrows (``→``) this app uses
raises ``UnicodeEncodeError`` and kills the frozen app before it does
any work (release run 44340376582: ``--preflight`` crashed with exit 1
instead of the expected 2; ``--version``/``--help`` crashed the same
way). Reconfigure both streams to UTF-8 with ``errors="replace"`` at
every entry point, before any output. The call is guarded so it can
never break startup (redirected, replaced, or already-UTF-8 streams).
"""

import sys


def reconfigure_std_streams_utf8() -> None:
    """Reconfigure stdout/stderr to UTF-8 (errors="replace") if possible.

    Never raises: a missing stream, a stream without ``reconfigure``
    (test doubles, pipes, ``io.StringIO``) and a stream whose
    reconfiguration fails are all left alone.
    """
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            continue
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            continue


def read_confirmation(prompt: str) -> str:
    """Read an interactive confirmation without trusting stdin text encoding.

    In the frozen Windows build, ``input()`` can return mangled text for
    Arabic piped/redirected input whatever the encoding, so a «نعم»
    confirmation never matched and the action always cancelled. Reading
    ``sys.stdin.buffer`` directly and decoding UTF-8 (with BOM) then
    cp1256 as a fallback avoids that. EOF raises ``EOFError`` so callers
    cancel cleanly.
    """
    try:
        sys.stdout.write(prompt)
        sys.stdout.flush()
    except (OSError, ValueError, AttributeError):
        pass
    stream = getattr(sys.stdin, "buffer", None)
    if stream is not None:
        try:
            # Bounded read: a confirmation is a few bytes; an endless
            # piped line must not be swallowed whole into memory. An
            # over-long line simply will not match and cancels.
            raw = stream.readline(4096)
            if len(raw) == 4096 and not raw.endswith(b"\n"):
                # Truncated line: "yes" + padding must not confirm.
                return ""
        except (OSError, ValueError) as error:
            # Closed stdin (headless/frozen) is a clean cancel, not a
            # traceback: callers already handle EOFError.
            raise EOFError from error
        if not raw:
            raise EOFError
        for encoding in ("utf-8-sig", "cp1256"):
            try:
                return raw.decode(encoding).strip()
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", "replace").strip()
    try:
        return input("").strip()
    except (OSError, ValueError) as error:
        raise EOFError from error
