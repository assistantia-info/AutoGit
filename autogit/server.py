"""API HTTP optionnelle pour pilotage LLM distant.

Serveur HTTP minimaliste (stdlib uniquement, aucun framework) qui expose
les operations autogit via REST. Concu pour le pilotage par un LLM outille
depuis une machine distante (ex: GLM via tunnel Cloudflare, Claude via
API, etc.).

Securite :
- Authentification Bearer token via AUTOGIT_API_TOKEN env var
- Toutes les operations passent par git_ops.run_git() -> securite enforced
- Aucune operation destructive possible (herite de security.py)

Lancement :
    export AUTOGIT_API_TOKEN="secret-token-here"
    python -m autogit.server --port 8002 --host 127.0.0.1

Endpoints :
    GET  /health    -> {"status": "ok", "version": "...", "git": "..."}
    GET  /status    -> etat du depot (branche, fichiers modifies, dernier commit)
    POST /commit    -> commit (body: {"message": "...", "branch": null})
    POST /push      -> push (body: {"branch": null, "remote": "origin"})
    POST /sync      -> commit + push (body: {"message": "...", "branch": null})
    GET  /history   -> historique (query: ?limit=20)

Reponses : JSON. Erreurs : {"error": "msg", "status": "error"} avec HTTP code adequat.

Note : ce module est OPTIONNEL. autogit reste utilisable sans server via
la CLI (autogit sync -m "..."). Le server n'est active que si l utilisateur
a besoin de pilotage distant.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, Optional
from urllib.parse import urlparse, parse_qs

from autogit import __version__
from autogit import git_ops


# ============================================================================
# Configuration
# ============================================================================

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8002


def _get_token() -> Optional[str]:
    """Recupere le token d authentification depuis env. None si non configure."""
    return os.environ.get("AUTOGIT_API_TOKEN")


def _resolve_cwd(query: Dict[str, Any], body: Dict[str, Any]) -> Optional[Any]:
    """Recupere le chemin du depot depuis la requete. None = CWD du server.

    Securite : le parametre cwd est volontairement non documente dans l API
    publique. Il permet a un meme server de piloter plusieurs depots si
    l utilisateur le souhaite (usage avance). Par defaut, le server opere
    sur son CWD de lancement.
    """
    cwd = body.get("cwd") or (query.get("cwd", [None])[0] if query else None)
    if cwd:
        from pathlib import Path
        return Path(cwd).expanduser().resolve()
    return None


# ============================================================================
# HTTP Handler
# ============================================================================

class AutogitHandler(BaseHTTPRequestHandler):
    """Handler HTTP pour l API autogit."""

    # Silencier les logs bruyants (un par requete)
    def log_message(self, format: str, *args: Any) -> None:
        # Logs handeles par session_log cote client si besoin
        pass

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth_check(self) -> bool:
        """Verifie le Bearer token. True si OK, False si KO."""
        token = _get_token()
        if not token:
            # Server configure sans token = mode dev local uniquement.
            # On autorise mais on log un warning dans la reponse 500 si besoin.
            return True
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            provided = auth[7:]
            # Comparaison temps constant pour eviter timing attacks
            if len(provided) != len(token):
                return False
            ok = True
            for a, b in zip(provided, token):
                if a != b:
                    ok = False
            return ok
        # Aussi supporter X-MCP-Token pour compat Electra
        x_token = self.headers.get("X-MCP-Token", "")
        if x_token and x_token == token:
            return True
        return False

    def _read_body(self) -> Dict[str, Any]:
        """Lit le body JSON de la requete. {} si vide ou invalide."""
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return {}
        if length <= 0:
            return {}
        try:
            raw = self.rfile.read(length).decode("utf-8")
            return json.loads(raw) if raw.strip() else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}

    # ========================================================================
    # Routing
    # ========================================================================

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)

        if not self._auth_check():
            self._send_json(401, {"error": "Unauthorized", "status": "error"})
            return

        if path == "/health":
            self._send_json(200, {
                "status": "ok",
                "version": __version__,
                "service": "autogit-server",
            })
            return

        if path == "/status":
            cwd = _resolve_cwd(query, {})
            result = git_ops.status(cwd=cwd)
            self._send_json(200, result)
            return

        if path == "/history":
            cwd = _resolve_cwd(query, {})
            try:
                limit = int(query.get("limit", ["20"])[0])
            except ValueError:
                limit = 20
            result = git_ops.history(limit=limit, cwd=cwd)
            self._send_json(200, result)
            return

        self._send_json(404, {"error": f"Not Found: {path}", "status": "error"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        body = self._read_body()

        if not self._auth_check():
            self._send_json(401, {"error": "Unauthorized", "status": "error"})
            return

        cwd = _resolve_cwd({}, body)

        if path == "/commit":
            message = body.get("message")
            if not message:
                self._send_json(400, {"error": "Missing 'message' in body", "status": "error"})
                return
            result = git_ops.commit(
                message=message,
                branch=body.get("branch"),
                cwd=cwd,
            )
            status_code = 200 if result.get("success") else 400
            self._send_json(status_code, result)
            return

        if path == "/push":
            result = git_ops.push(
                branch=body.get("branch"),
                remote=body.get("remote", "origin"),
                cwd=cwd,
            )
            status_code = 200 if result.get("success") else 400
            self._send_json(status_code, result)
            return

        if path == "/sync":
            message = body.get("message")
            if not message:
                self._send_json(400, {"error": "Missing 'message' in body", "status": "error"})
                return
            result = git_ops.sync(
                message=message,
                branch=body.get("branch"),
                remote=body.get("remote", "origin"),
                cwd=cwd,
            )
            status_code = 200 if result.get("success") else 400
            self._send_json(status_code, result)
            return

        self._send_json(404, {"error": f"Not Found: {path}", "status": "error"})


# ============================================================================
# Server entry point
# ============================================================================

def serve(host: str, port: int) -> None:
    """Demarre le serveur HTTP sur host:port."""
    server = HTTPServer((host, port), AutogitHandler)
    token = _get_token()
    if not token:
        print(f"[autogit-server] WARNING : AUTOGIT_API_TOKEN non configure.", file=sys.stderr)
        print(f"[autogit-server] Mode non authentifie. A utiliser uniquement en dev local.", file=sys.stderr)
    print(f"[autogit-server] v{__version__} ecoute sur http://{host}:{port}", file=sys.stderr)
    print(f"[autogit-server] Endpoints: /health /status /commit /push /sync /history", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print(f"[autogit-server] Arret demande.", file=sys.stderr)
        server.server_close()


def main() -> int:
    """Entry point CLI pour le server."""
    parser = argparse.ArgumentParser(
        prog="autogit-server",
        description="API HTTP optionnelle pour pilotage LLM distant",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Host (defaut: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Port (defaut: {DEFAULT_PORT})")
    args = parser.parse_args()
    serve(args.host, args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())