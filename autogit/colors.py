"""Couleurs terminal cross-platform avec auto-desactivation si non-TTY.

Auto-desactivation :
- Si stdout n'est pas un TTY (pipe, fichier, rediction) -> codes ANSI desactives
- Sur Windows 10+ : active ENABLE_VIRTUAL_TERMINAL_PROCESSING via kernel32
- Sur Windows legacy (cmd.exe sans VT) : codes ANSI ignorés silencieusement

Extraction : tools/autogit_cli.py lignes 58-114 (version Electra).
Aucune modification fonctionnelle, juste packaging standalone.
"""

from __future__ import annotations

import os
import sys
from typing import Optional


class Color:
    """Codes ANSI avec auto-desactivation si sortie non-TTY ou Windows legacy."""

    CYAN = "\033[36m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    RED = "\033[31m"
    DARK_GRAY = "\033[90m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

    _enabled: Optional[bool] = None

    @classmethod
    def _check_enabled(cls) -> bool:
        if cls._enabled is not None:
            return cls._enabled
        # Desactiver si stdout n est pas un TTY (pipe, fichier, CI)
        if not sys.stdout.isatty():
            cls._enabled = False
            return False
        # Activer les codes ANSI sur Windows 10+ (cmd.exe legacy les ignore)
        if os.name == "nt":
            try:
                import ctypes
                kernel32 = ctypes.windll.kernel32
                # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
                kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
            except Exception:
                pass
        cls._enabled = True
        return True

    @classmethod
    def wrap(cls, text: str, color: str) -> str:
        if not cls._check_enabled():
            return text
        return f"{color}{text}{cls.RESET}"


def info(msg: str) -> None:
    print(Color.wrap(msg, Color.CYAN))


def ok(msg: str) -> None:
    print(Color.wrap(msg, Color.GREEN))


def warn(msg: str) -> None:
    print(Color.wrap(msg, Color.YELLOW))


def err(msg: str) -> None:
    print(Color.wrap(msg, Color.RED), file=sys.stderr)


def dim(msg: str) -> None:
    print(Color.wrap(msg, Color.DARK_GRAY))