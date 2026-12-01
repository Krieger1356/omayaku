"""Cross-display-server clipboard & primary selection helpers (Wayland + X11)."""

from __future__ import annotations

import os
import shutil
import subprocess


def _run_capture(cmd: list[str], timeout: float = 1.5) -> str | None:
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
        if res.returncode == 0:
            return res.stdout.decode("utf-8", errors="replace").strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _run_write(cmd: list[str], text: str, timeout: float = 1.5) -> bool:
    try:
        res = subprocess.run(
            cmd,
            input=text.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def read_clipboard(*, prefer_primary: bool = True) -> str:
    """Read highlighted primary selection (if preferred) or standard clipboard."""
    is_wayland = bool(os.environ.get("WAYLAND_DISPLAY"))

    commands: list[list[str]] = []
    if is_wayland and shutil.which("wl-paste"):
        if prefer_primary:
            commands.append(["wl-paste", "--primary", "--no-newline"])
        commands.append(["wl-paste", "--no-newline"])
    else:
        if shutil.which("xclip"):
            if prefer_primary:
                commands.append(["xclip", "-selection", "primary", "-o"])
            commands.append(["xclip", "-selection", "clipboard", "-o"])
        if shutil.which("xsel"):
            if prefer_primary:
                commands.append(["xsel", "--primary", "--output"])
            commands.append(["xsel", "--clipboard", "--output"])
        if shutil.which("wl-paste"):
            if prefer_primary:
                commands.append(["wl-paste", "--primary", "--no-newline"])
            commands.append(["wl-paste", "--no-newline"])

    for cmd in commands:
        val = _run_capture(cmd)
        if val:
            return val
    return ""


def write_clipboard(text: str) -> bool:
    """Copy text to the OS clipboard."""
    if not text:
        return False
    is_wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
    commands: list[list[str]] = []
    if is_wayland and shutil.which("wl-copy"):
        commands.append(["wl-copy"])
    if shutil.which("xclip"):
        commands.append(["xclip", "-selection", "clipboard", "-i"])
    if shutil.which("xsel"):
        commands.append(["xsel", "--clipboard", "--input"])
    if not is_wayland and shutil.which("wl-copy"):
        commands.append(["wl-copy"])

    for cmd in commands:
        if _run_write(cmd, text):
            return True
    return False
