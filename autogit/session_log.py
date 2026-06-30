"""Logs de session CLI : un fichier .log date par session.

Stockage par defaut : dossier `~/.autogit/logs/` (standalone, multi-plateforme).
Override via AUTOGIT_LOG_DIR env var.

Format : un fichier par session, nomme `session_YYYYMMDD_HHMMSS.log`.
Chaque ligne : `YYYY-MM-DD HH:MM:SS\\tmessage`.

Extraction : tools/autogit_cli.py lignes 397-429 (version Electra).
Adaptation standalone : chemin par defaut change de `data/logs/autogit_cli/`
(chemin relatif projet Electra) vers `~/.autogit/logs/` (home user).
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import List, Optional


def _default_log_root() -> Path:
    """Retourne le dossier de logs par defaut (~/.autogit/logs/)."""
    env = os.environ.get("AUTOGIT_LOG_DIR")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".autogit" / "logs"


def get_log_file_path(log_root: Optional[Path] = None) -> Path:
    """Retourne le chemin d un fichier de log date pour la session courante.

    Cree le dossier parent si necessaire.
    """
    root = log_root or _default_log_root()
    root.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return root / f"session_{ts}.log"


def log_session(log_file: Optional[Path], message: str) -> None:
    """Ecrit une ligne datee dans le fichier de log de session.

    Best-effort : n echoue jamais silencieusement (logging ne doit pas bloquer).
    """
    if not log_file:
        return
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"{ts}\t{message}\n")
    except Exception:
        pass


def list_session_logs(log_root: Optional[Path] = None) -> List[Path]:
    """Liste les fichiers de log de session tries par date descendante."""
    root = log_root or _default_log_root()
    if not root.exists():
        return []
    logs = sorted(
        root.glob("session_*.log"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return logs