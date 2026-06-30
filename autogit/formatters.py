"""Formatters NL (Natural Language) compacts pour la sortie CLI.

Un formateur par commande. Si la structure du dict est inattendue, fallback
vers JSON compact. Active via `--json` pour bypass total (JSON indent).

Extraction : tools/autogit_cli.py lignes 770-901 (version Electra).
Aucune modification fonctionnelle, juste packaging standalone.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional


def status(result: Dict[str, Any]) -> str:
    """Formate git_ops.status() -> NL compact."""
    branch = result.get("current_branch") or "(detached HEAD)"
    has_changes = result.get("has_changes", False)
    last_commit = result.get("last_commit", "")
    status_output = result.get("status", "")
    parts = [f"autogit : Branche : {branch}"]
    if has_changes and status_output:
        n_files = len([l for l in status_output.strip().split("\n") if l.strip()])
        parts.append(f"{n_files} fichier(s) modifie(s) non commites")
    else:
        parts.append("Depot propre")
    if last_commit:
        parts.append(f"Dernier commit : {last_commit}")
    return ". ".join(parts) + "."


def ready(result: Dict[str, Any]) -> str:
    """Formate git_ops.ready() -> NL compact."""
    if result.get("ready", False):
        branch = result.get("branch", "?")
        provider = result.get("provider", "?")
        return f"autogit pret. Branche : {branch}. Provider : {provider}."
    error = result.get("error", "raison inconnue")
    return f"autogit NON pret : {error}"


def branches(result: Dict[str, Any]) -> str:
    """Formate git_ops.branches() -> NL compact."""
    branch_list = result.get("branches", [])
    current = result.get("current") or "(detached HEAD)"
    if not branch_list:
        return f"Aucune branche. Branche courante : {current}"
    lines = [f"Branches ({len(branch_list)}, courante : {current}) :"]
    for b in branch_list:
        prefix = "* " if b == current else "  "
        lines.append(f"{prefix}{b}")
    return "\n".join(lines)


def branch(result: Dict[str, Any]) -> str:
    """Formate git_ops.branch() -> NL compact."""
    if result.get("success"):
        return f"Branche OK : {result.get('message', result.get('branch', '?'))}"
    return f"Erreur branche : {result.get('error', 'echec')}"


def commit(result: Dict[str, Any]) -> str:
    """Formate git_ops.commit() -> NL compact."""
    if result.get("success"):
        commit_hash = result.get("commit_hash", "?")
        if isinstance(commit_hash, str) and commit_hash:
            commit_hash = commit_hash[:8]
        branch = result.get("branch", "?")
        msg = result.get("message", "")
        note = result.get("note", "")
        out = f"Commit OK sur {branch} : {commit_hash or '(no hash)'}"
        if msg:
            out += f"\n  Message : {msg}"
        if note:
            out += f"\n  Note : {note}"
        return out
    return f"Erreur commit : {result.get('error', 'echec')}"


def push(result: Dict[str, Any]) -> str:
    """Formate git_ops.push() -> NL compact."""
    if result.get("success"):
        branch = result.get("branch", "?")
        pushed = result.get("pushed", True)
        return f"Push OK sur {branch}. Pushed : {pushed}"
    return f"Erreur push : {result.get('error', 'echec')}"


def sync(result: Dict[str, Any]) -> str:
    """Formate git_ops.sync() -> NL compact."""
    if result.get("success"):
        branch = result.get("branch", "?")
        commit_hash = result.get("commit_hash", "?")
        if isinstance(commit_hash, str) and commit_hash:
            commit_hash = commit_hash[:8]
        pushed = result.get("pushed", True)
        out = f"Sync OK sur {branch} : commit {commit_hash or '(no hash)'}, pushed : {pushed}"
        if not pushed:
            out += f"\n  Push error : {result.get('push_error', '?')}"
        return out
    return f"Erreur sync : {result.get('error', 'echec')}"


def history(result: Dict[str, Any]) -> str:
    """Formate git_ops.history() -> NL compact."""
    commits = result.get("commits", [])
    if not commits:
        return "Historique : aucun commit trouve."
    lines = [f"Historique ({len(commits)} commits) :"]
    for c in commits:
        lines.append(f"  {c}")
    return "\n".join(lines)


def exclude(result: Dict[str, Any]) -> str:
    """Formate git_ops.exclude() -> NL compact."""
    if result.get("success"):
        excluded = result.get("excluded", [])
        return f"Exclusion OK : {len(excluded)} fichier(s) exclu(s) du repo distant (conserves en local)."
    errors = result.get("errors", [])
    excluded = result.get("excluded", [])
    parts = [f"Exclusion partielle : {len(excluded)} OK, {len(errors)} erreur(s)."]
    for e in errors:
        parts.append(f"  - {e}")
    return "\n".join(parts)


def backup(result: Dict[str, Any]) -> str:
    """Formate git_ops.backup() -> NL compact."""
    if result.get("success"):
        d = result.get("backup_dir", "?")
        copied = result.get("copied", 0)
        missing = result.get("missing", 0)
        return f"Backup OK : {d}\n  {copied} fichier(s) copie(s), {missing} manquant(s)"
    return f"Erreur backup : {result.get('error', 'echec')}"


# Registre des formateurs par commande
FORMATTERS = {
    "status": status,
    "ready": ready,
    "branches": branches,
    "branch": branch,
    "commit": commit,
    "push": push,
    "sync": sync,
    "history": history,
    "exclude": exclude,
    "backup": backup,
}


def format_result(result: Dict[str, Any], command: Optional[str], as_json: bool = False) -> str:
    """Formatage dispatch : JSON si --json, NL compact via formatter sinon, fallback JSON compact."""
    if as_json:
        return json.dumps(result, ensure_ascii=False, indent=2)
    if command and command in FORMATTERS:
        out = FORMATTERS[command](result)
        if out:
            return out
    return json.dumps(result, ensure_ascii=False)