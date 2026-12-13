"""Open text in the user's editor, like `git commit` does."""

import os
import shlex
import subprocess
import tempfile
from pathlib import Path


def default_editor() -> str:
    """$VISUAL, then $EDITOR, then a sensible default for the platform."""
    return (
        os.environ.get("VISUAL")
        or os.environ.get("EDITOR")
        or ("notepad" if os.name == "nt" else "nano")
    )


def edit_text(text: str, suffix: str = ".txt") -> str:
    """Write ``text`` to a temporary file, open it in the editor and return what was saved."""
    with tempfile.NamedTemporaryFile("w", suffix=suffix, delete=False, encoding="utf-8") as file:
        file.write(text)
    path = Path(file.name)
    try:
        subprocess.run([*shlex.split(default_editor()), str(path)], check=True)
        return path.read_text(encoding="utf-8")
    finally:
        path.unlink(missing_ok=True)
