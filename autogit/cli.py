"""CLI principale autogit -- parser, commandes, menu interactif, mode auto.

Trois modes d execution :
1. CLI direct : `autogit status`, `autogit sync -m "msg"`, etc.
2. Menu interactif : `autogit` (sans sous-commande) -- menu 14 options
3. Mode auto : `autogit --auto [--auto-message "msg"]` -- cron-friendly

Extraction : tools/autogit_cli.py (version Electra).
Adaptations standalone :
- Suppression de la couche HTTP (_request) -> appel direct git_ops.*
- Bug cmd_clean (reference a fonction supprimee) non reproduit -> menu utilisable
- DEFAULT_BASE_URL supprime (pas d API HTTP en standalone)
- --base-url supprime du parser (non pertinent)
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from autogit import __version__
from autogit import colors
from autogit import formatters
from autogit import git_ops
from autogit import session_log
from autogit.colors import Color, dim, err, info, ok, warn

# Lazy import : claude_integration est optionnel (paquet anthropic non requis)
# On importe seulement quand une commande ai-* est appelee.
_claude_integration = None


def _get_claude():
    """Lazy loader pour claude_integration. Leve SystemExit si indisponible."""
    global _claude_integration
    if _claude_integration is None:
        try:
            from autogit import claude_integration
            _claude_integration = claude_integration
        except ImportError as e:
            err(f"Module claude_integration indisponible : {e}")
            raise SystemExit(1)
    return _claude_integration


DEFAULT_REMOTE = "origin"
DEFAULT_TIMEOUT = 60


# ============================================================================
# Helper : detecter le depot courant
# ============================================================================

def _get_cwd(args: argparse.Namespace) -> Optional[Path]:
    """Retourne le chemin du depot Git a utiliser.

    Priorite :
    1. --cwd explicite (si present sur le parser)
    2. CWD du processus
    """
    explicit = getattr(args, "cwd", None)
    if explicit:
        return Path(explicit).expanduser().resolve()
    return Path.cwd()


# ============================================================================
# Command handlers
# ============================================================================

def cmd_status(args: argparse.Namespace) -> int:
    cwd = _get_cwd(args)
    result = git_ops.status(cwd=cwd, remote=args.remote)
    print(formatters.format_result(result, "status", as_json=args.json))
    return 0


def cmd_ready(args: argparse.Namespace) -> int:
    cwd = _get_cwd(args)
    result = git_ops.ready(cwd=cwd, remote=args.remote)
    print(formatters.format_result(result, "ready", as_json=args.json))
    return 0


def cmd_branches(args: argparse.Namespace) -> int:
    cwd = _get_cwd(args)
    result = git_ops.branches(cwd=cwd)
    print(formatters.format_result(result, "branches", as_json=args.json))
    return 0


def cmd_branch(args: argparse.Namespace) -> int:
    if not args.name:
        err("Usage: autogit branch <name> [--create]")
        return 2
    cwd = _get_cwd(args)
    result = git_ops.branch(name=args.name, create=args.create, cwd=cwd)
    print(formatters.format_result(result, "branch", as_json=args.json))
    return 0 if result.get("success") else 1


def cmd_commit(args: argparse.Namespace) -> int:
    if not args.message:
        err("Usage: autogit commit -m <message>")
        return 2
    cwd = _get_cwd(args)
    result = git_ops.commit(message=args.message, branch=args.branch, cwd=cwd)
    print(formatters.format_result(result, "commit", as_json=args.json))
    return 0 if result.get("success") else 1


def cmd_push(args: argparse.Namespace) -> int:
    cwd = _get_cwd(args)
    result = git_ops.push(branch=args.branch, remote=args.remote, cwd=cwd, timeout=args.timeout)
    print(formatters.format_result(result, "push", as_json=args.json))
    return 0 if result.get("success") else 1


def cmd_sync(args: argparse.Namespace) -> int:
    """commit + push -- sequence canonique."""
    if not args.message:
        err("Usage: autogit sync -m <message>")
        return 2
    cwd = _get_cwd(args)
    result = git_ops.sync(
        message=args.message,
        branch=args.branch,
        remote=args.remote,
        cwd=cwd,
        timeout=args.timeout,
    )
    print(formatters.format_result(result, "sync", as_json=args.json))
    return 0 if result.get("success") else 1


def cmd_history(args: argparse.Namespace) -> int:
    cwd = _get_cwd(args)
    result = git_ops.history(limit=args.limit, cwd=cwd)
    print(formatters.format_result(result, "history", as_json=args.json))
    return 0


# ============================================================================
# Commandes AI (integration Claude API optionnelle)
# ============================================================================

def cmd_ai_commit(args: argparse.Namespace) -> int:
    """Genere un message de commit via Claude en analysant le diff staged.

    Etapes :
    1. Recuperer le diff staged (git diff --cached)
    2. Si vide, fallback sur git diff (unstaged) + git add -A
    3. Appeler claude_integration.generate_commit_message(diff)
    4. Afficher le message propose
    5. Si --apply : effectuer le commit avec ce message
    6. Si --apply + --push : commit + push (sequence sync)
    """
    claude = _get_claude()
    cwd = _get_cwd(args)

    # 1. Recuperer le diff staged
    rc, diff_staged, _ = git_ops.run_git(["diff", "--cached"], cwd=cwd, timeout=15)
    diff = diff_staged

    # 2. Fallback sur unstaged si staged vide
    if not diff.strip():
        info("Aucun changement staged. Recuperation du diff unstaged...")
        rc, diff_unstaged, _ = git_ops.run_git(["diff"], cwd=cwd, timeout=15)
        diff = diff_unstaged
        if not diff.strip():
            # Inclure aussi les fichiers non suivis
            untracked = git_ops.get_untracked_files(cwd=cwd)
            if untracked:
                info(f"Stage de {len(untracked)} fichier(s) non suivi(s)...")
                for f in untracked:
                    git_ops.run_git(["add", "--", f], cwd=cwd, timeout=10)
                rc, diff_staged2, _ = git_ops.run_git(["diff", "--cached"], cwd=cwd, timeout=15)
                diff = diff_staged2

    if not diff.strip():
        err("Aucun changement a committer (staged, unstaged ou untracked).")
        return 1

    info(f"Analyse du diff ({len(diff)} caracteres) par Claude...")
    try:
        message = claude.generate_commit_message(
            diff=diff,
            model=args.model,
        )
    except claude.ClaudeNotAvailableError as e:
        err(str(e))
        return 1
    except Exception as e:
        err(f"Erreur Claude API : {e}")
        return 1

    ok(f"Message propose : {message}")

    if args.json:
        import json
        print(json.dumps({
            "success": True,
            "message": message,
            "diff_size": len(diff),
            "model": args.model,
            "applied": False,
        }, ensure_ascii=False, indent=2))
        return 0

    # Confirmation interactive (sauf --yes)
    if not args.yes:
        if sys.stdin.isatty():
            try:
                confirm = input("\nUtiliser ce message ? (y/n/e=editer) : ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return 0
        else:
            err("Mode non-interactif : utiliser --yes pour appliquer automatiquement.")
            return 0

        if confirm == "e":
            # Editer le message
            try:
                message = input("Message edite : ").strip() or message
            except (EOFError, KeyboardInterrupt):
                return 0
        elif confirm != "y":
            info("Commit annule.")
            return 0

    # Appliquer le commit
    if args.apply or args.yes or args.push:
        info(f"Commit avec message : {message}")
        result = git_ops.commit(message=message, branch=args.branch, cwd=cwd)
        if not result.get("success"):
            err(f"Erreur commit : {result.get('error', 'echec')}")
            return 1

        commit_hash = result.get("commit_hash", "?")
        if isinstance(commit_hash, str) and commit_hash:
            commit_hash = commit_hash[:8]
        ok(f"Commit cree : {commit_hash}")

        # Push optionnel
        if args.push:
            info("Push vers le remote...")
            push_result = git_ops.push(
                branch=args.branch,
                remote=args.remote,
                cwd=cwd,
                timeout=args.timeout,
            )
            if push_result.get("success"):
                ok(f"Push OK sur {push_result.get('branch', '?')}")
            else:
                err(f"Erreur push : {push_result.get('error', 'echec')}")
                return 1

    return 0


def cmd_ai_resolve(args: argparse.Namespace) -> int:
    """Propose une resolution pour un fichier en conflit git.

    Etapes :
    1. Verifier que le fichier contient des marqueurs de conflit
    2. Appeler claude_integration.resolve_conflicts(file_path)
    3. Afficher la resolution proposee
    4. Si --apply : ecrire le contenu resolu dans le fichier
    5. Si --apply + --stage : git add le fichier resolu
    """
    claude = _get_claude()

    if not args.file:
        err("Usage: autogit ai-resolve <file>")
        return 2

    file_path = args.file
    if not Path(file_path).exists():
        # Si --cwd fourni, chercher relativement
        cwd = _get_cwd(args)
        candidate = cwd / file_path if cwd else Path(file_path)
        if candidate.exists():
            file_path = str(candidate)
        else:
            err(f"Fichier introuvable : {file_path}")
            return 1

    info(f"Analyse du fichier en conflit : {file_path}")
    try:
        result = claude.resolve_conflicts(
            file_path=file_path,
            model=args.model,
        )
    except claude.ClaudeNotAvailableError as e:
        err(str(e))
        return 1
    except FileNotFoundError as e:
        err(str(e))
        return 1
    except ValueError as e:
        err(str(e))
        return 1
    except Exception as e:
        err(f"Erreur Claude API : {e}")
        return 1

    resolved = result.get("resolved_content", "")
    explanation = result.get("explanation", "")

    if args.json:
        import json
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    ok("Resolution proposee :")
    if explanation:
        info(f"Raisonnement : {explanation}")
    print()
    print("--- Contenu resolu ---")
    print(resolved)
    print("--- Fin ---")
    print()

    # Confirmation interactive
    if not args.yes:
        if sys.stdin.isatty():
            try:
                confirm = input("Appliquer cette resolution ? (y/n) : ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return 0
        else:
            err("Mode non-interactif : utiliser --yes pour appliquer automatiquement.")
            return 0

        if confirm != "y":
            info("Resolution annulee.")
            return 0

    # Appliquer
    info(f"Ecriture de la resolution dans {file_path}...")
    try:
        Path(file_path).write_text(resolved, encoding="utf-8")
    except Exception as e:
        err(f"Erreur ecriture : {e}")
        return 1
    ok("Fichier resolu ecrit.")

    # Stage optionnel
    if args.stage:
        cwd = _get_cwd(args)
        info("Stage du fichier resolu...")
        rc, _, err_msg = git_ops.run_git(["add", "--", file_path], cwd=cwd, timeout=10)
        if rc != 0:
            err(f"Erreur git add : {err_msg}")
            return 1
        ok("Fichier stage. Verifiez avec 'autogit status' avant de commit.")

    return 0


def cmd_ai_summary(args: argparse.Namespace) -> int:
    """Resume les N derniers commits via Claude.

    Etapes :
    1. Recuperer l historique (git log -n N --oneline)
    2. Appeler claude_integration.summarize_changes(commits)
    3. Afficher le resume
    """
    claude = _get_claude()
    cwd = _get_cwd(args)

    limit = args.limit if hasattr(args, "limit") else 10
    history_result = git_ops.history(limit=limit, cwd=cwd)
    commits = history_result.get("commits", [])

    if not commits:
        info("Aucun commit a resumer.")
        return 0

    info(f"Resume des {len(commits)} dernier(s) commit(s) par Claude...")
    try:
        summary = claude.summarize_changes(
            commits=commits,
            model=args.model,
        )
    except claude.ClaudeNotAvailableError as e:
        err(str(e))
        return 1
    except Exception as e:
        err(f"Erreur Claude API : {e}")
        return 1

    if args.json:
        import json
        print(json.dumps({
            "success": True,
            "commits_count": len(commits),
            "model": args.model,
            "summary": summary,
        }, ensure_ascii=False, indent=2))
        return 0

    ok(f"Resume des {len(commits)} dernier(s) commit(s) :")
    print()
    print(summary)
    return 0


def cmd_ai_status(args: argparse.Namespace) -> int:
    """Affiche le statut de l integration Claude (SDK + cle API)."""
    claude = _get_claude()
    diag = claude.status()

    if args.json:
        import json
        print(json.dumps(diag, ensure_ascii=False, indent=2))
        return 0

    print(f"Integration Claude API -- Statut")
    print(f"  SDK installe     : {'OUI' if diag['sdk_installed'] else 'NON'}")
    if diag["sdk_version"]:
        print(f"  Version SDK      : {diag['sdk_version']}")
    print(f"  Cle API definie  : {'OUI' if diag['api_key_set'] else 'NON'}")
    if diag["api_key_preview"]:
        print(f"  Apercu cle       : {diag['api_key_preview']}")
    print(f"  Modele par defaut: {diag['default_model']}")
    print(f"  Disponibilite    : {'OK' if diag['available'] else 'INDISPONIBLE'}")
    if not diag["available"]:
        print()
        info("Pour activer l integration Claude :")
        if not diag["sdk_installed"]:
            print("  1. Installer le SDK : pip install autogit[ai]")
        if not diag["api_key_set"]:
            print("  2. Definir la cle   : export ANTHROPIC_API_KEY=sk-ant-...")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    """Verifie l etat Git (HEAD, merge/rebase/cherry-pick, conflits)."""
    cwd = _get_cwd(args)
    is_ok = git_ops.check_git_state(cwd=cwd, verbose=True)
    return 0 if is_ok else 1


def cmd_untracked(args: argparse.Namespace) -> int:
    """Liste les fichiers non suivis (??). AUCUNE suppression locale."""
    cwd = _get_cwd(args)
    untracked = git_ops.get_untracked_files(cwd=cwd)
    if not untracked:
        ok("Aucun fichier non suivi (??) detecte.")
        return 0

    info(f"Fichiers non suivis detectes ({len(untracked)}) :")
    for f in untracked[:50]:
        print(f"  ?? {f}")
    if len(untracked) > 50:
        dim(f"  ... et {len(untracked) - 50} autre(s)")

    # Mode non-interactif : juste lister
    if args.json or not sys.stdin.isatty():
        return 0

    # Mode interactif : proposer actions NON destructives
    print()
    print("1. Ajouter tous ces fichiers au suivi Git (git add)")
    print("2. Les ignorer (utiliser 'exclude')")
    print("3. Retour sans rien faire")
    print()
    print(Color.wrap("Note : autogit ne supprime jamais de fichiers locaux.", Color.DARK_GRAY))
    print(Color.wrap("Pour exclure un fichier du repo distant, utiliser 'exclude'.", Color.DARK_GRAY))
    print()
    try:
        choice = input("Choix : ").strip()
    except (EOFError, KeyboardInterrupt):
        return 0

    if choice == "1":
        for f in untracked:
            rc, _, err_msg = git_ops.run_git(["add", "--", f], cwd=cwd, timeout=10)
            if rc != 0:
                err(f"Erreur git add {f} : {err_msg}")
        ok("Fichiers non suivis ajoutes au suivi Git.")
    elif choice == "2":
        info("Utilisez 'autogit exclude <files...>' pour ajouter des fichiers au .gitignore.")
    else:
        info("Retour sans action.")
    return 0


def cmd_exclude(args: argparse.Namespace) -> int:
    """Exclut des fichiers du repo distant Git SANS toucher au disque local.

    Workflow (securise) :
    1. git rm --cached <file> (desindexe, fichier reste sur disque)
    2. Ajout au .gitignore
    3. Commit + push (sauf --no-commit)
    """
    cwd = _get_cwd(args)
    tracked = git_ops.get_tracked_files(cwd=cwd)
    if not tracked:
        info("Aucun fichier suivi par Git.")
        return 0

    # Selectionner les fichiers a exclure
    files_to_exclude = []
    if args.files:
        files_to_exclude = list(args.files)
    elif sys.stdin.isatty():
        info(f"Fichiers suivis par Git ({len(tracked)}) :")
        for i, f in enumerate(tracked[:100], 1):
            print(f"  {i:4d}. {f}")
        if len(tracked) > 100:
            dim(f"  ... et {len(tracked) - 100} autre(s) (utilisez --files pour les designer)")
        print()
        print(Color.wrap("Note : les fichiers seront desindexes du repo distant (git rm --cached)", Color.DARK_GRAY))
        print(Color.wrap("et ajoutes au .gitignore. Ils resteront sur le disque local.", Color.DARK_GRAY))
        print()
        try:
            choice = input("Numeros des fichiers a exclure (separes par virgule) : ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if not choice:
            info("Aucune selection. Annulation.")
            return 0
        for part in choice.split(","):
            part = part.strip()
            if part.isdigit():
                n = int(part)
                if 1 <= n <= len(tracked):
                    files_to_exclude.append(tracked[n - 1])
                else:
                    warn(f"  Numero hors range : {n}")
    else:
        info(f"Fichiers suivis par Git ({len(tracked)}). Utilisez --files <path1> <path2> pour exclure.")
        return 0

    if not files_to_exclude:
        info("Aucun fichier a exclure. Annulation.")
        return 0

    # Valider que les fichiers existent dans tracked
    invalid = [f for f in files_to_exclude if f not in tracked]
    if invalid:
        warn(f"Fichiers non suivis par Git (ignores) : {invalid}")
        files_to_exclude = [f for f in files_to_exclude if f in tracked]
        if not files_to_exclude:
            err("Aucun fichier valide a exclure.")
            return 1

    # Recapitulatif
    warn(f"Fichiers qui seront exclus du repo distant ({len(files_to_exclude)}) :")
    for f in files_to_exclude[:20]:
        print(f"  - {f}")
    if len(files_to_exclude) > 20:
        dim(f"  ... et {len(files_to_exclude) - 20} autre(s)")
    print()
    print(Color.wrap("Actions qui seront effectuees :", Color.CYAN))
    print(Color.wrap("  - git rm --cached <file> (desindexe, fichier reste sur disque)", Color.CYAN))
    print(Color.wrap("  - Ajout au .gitignore", Color.CYAN))
    print(Color.wrap("  - Commit + push", Color.CYAN))
    print()

    # Confirmation
    if args.force:
        confirm = "y"
    elif sys.stdin.isatty():
        try:
            confirm = input("Confirmer l exclusion du repo distant ? (y/n) : ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 0
    else:
        err("Exclusion non-interactive refusee sans --force.")
        return 1

    if confirm != "y":
        info("Exclusion annulee.")
        return 0

    # Executer
    result = git_ops.exclude(
        files=files_to_exclude,
        cwd=cwd,
        remote=DEFAULT_REMOTE,
        no_commit=args.no_commit,
        custom_message=args.message,
        timeout=args.timeout,
    )
    print(formatters.format_result(result, "exclude", as_json=args.json))
    info(Color.wrap("Les fichiers restent intacts sur le disque local.", Color.GREEN))
    return 0 if result.get("success") else 1


def cmd_backup(args: argparse.Namespace) -> int:
    """Sauvegarde les fichiers suivis par Git dans un dossier date."""
    cwd = _get_cwd(args)
    backup_dir = Path(args.backup_dir).expanduser() if args.backup_dir else None
    result = git_ops.backup(backup_dir=backup_dir, cwd=cwd)
    print(formatters.format_result(result, "backup", as_json=args.json))
    return 0 if result.get("success") else 1


def cmd_session_logs(args: argparse.Namespace) -> int:
    """Liste les logs de session CLI, ou affiche un log specifique."""
    logs = session_log.list_session_logs()
    if not logs:
        info("Aucun log de session CLI trouve.")
        return 0

    info(f"Logs de session CLI disponibles ({len(logs)}) :")
    for i, log in enumerate(logs[:20], 1):
        mtime = datetime.fromtimestamp(log.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        size = log.stat().st_size
        print(f"  {i}. {log.name}  ({mtime}, {size} octets)")
    if len(logs) > 20:
        dim(f"  ... et {len(logs) - 20} autre(s)")

    if args.all or args.json:
        return 0

    if not sys.stdin.isatty():
        return 0
    try:
        choice = input("\nNumero du log a afficher (ou Entree pour annuler) : ").strip()
    except (EOFError, KeyboardInterrupt):
        return 0
    if not choice:
        return 0
    try:
        n = int(choice)
    except ValueError:
        warn("Choix invalide.")
        return 1
    if n < 1 or n > len(logs):
        warn("Numero hors range.")
        return 1
    selected = logs[n - 1]
    info(f"=== Contenu de {selected.name} ===")
    try:
        print(selected.read_text(encoding="utf-8"))
    except Exception as e:
        err(f"Erreur lecture : {e}")
        return 1
    info("=== Fin du log ===")
    return 0


# ============================================================================
# Argparse
# ============================================================================

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="autogit",
        description=f"autogit v{__version__} -- CLI Python universelle pour Git (standalone).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  autogit status\n"
            "  autogit branches\n"
            '  autogit commit -m "fix: correction bug"\n'
            '  autogit sync -m "feat: nouvelle fonctionnalite"\n'
            "  autogit history -n 10\n"
            "  autogit --auto\n"
            "\n"
            "Sans sous-commande : menu interactif.\n"
            "Logs de session : ~/.autogit/logs/ (override via AUTOGIT_LOG_DIR).\n"
            "Securite : la CLI ne supprime JAMAIS de fichiers du disque local."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Sortie JSON brute (defaut: NL compact)",
    )
    parser.add_argument(
        "--cwd",
        default=None,
        help="Repertoire du depot Git (defaut: repertoire courant)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"Timeout en secondes pour les operations git (defaut: {DEFAULT_TIMEOUT})",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"autogit {__version__}",
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Mode auto : commit+push non-interactif avec message auto-genere (cron-friendly).",
    )
    parser.add_argument(
        "--auto-message",
        default=None,
        help="Message de commit personnalise en mode --auto (defaut: 'patch YYYYMMDD_HHMMSS')",
    )

    sub = parser.add_subparsers(dest="command", required=False, metavar="<command>")

    # status
    p_status = sub.add_parser("status", help="Etat Git courant")
    p_status.add_argument("-r", "--remote", default=DEFAULT_REMOTE)
    p_status.set_defaults(func=cmd_status)

    # ready
    p_ready = sub.add_parser("ready", help="Verifie que le depot est pret")
    p_ready.add_argument("-r", "--remote", default=DEFAULT_REMOTE)
    p_ready.set_defaults(func=cmd_ready)

    # branches
    p_branches = sub.add_parser("branches", help="Liste les branches Git")
    p_branches.set_defaults(func=cmd_branches)

    # branch
    p_branch = sub.add_parser("branch", help="Cree ou change de branche")
    p_branch.add_argument("name", help="Nom de la branche")
    p_branch.add_argument("--create", action="store_true", help="Creer la branche si absente")
    p_branch.set_defaults(func=cmd_branch)

    # commit
    p_commit = sub.add_parser("commit", help="Commit")
    p_commit.add_argument("-m", "--message", required=True, help="Message de commit")
    p_commit.add_argument("-b", "--branch", default=None, help="Branche cible")
    p_commit.add_argument("-r", "--remote", default=DEFAULT_REMOTE)
    p_commit.add_argument("-t", "--timeout", type=int, default=DEFAULT_TIMEOUT)
    p_commit.set_defaults(func=cmd_commit)

    # push
    p_push = sub.add_parser("push", help="Push vers le remote")
    p_push.add_argument("-b", "--branch", default=None)
    p_push.add_argument("-r", "--remote", default=DEFAULT_REMOTE)
    p_push.add_argument("-t", "--timeout", type=int, default=DEFAULT_TIMEOUT)
    p_push.set_defaults(func=cmd_push)

    # sync
    p_sync = sub.add_parser("sync", help="Sequence canonique commit + push")
    p_sync.add_argument("-m", "--message", required=True, help="Message de commit")
    p_sync.add_argument("-b", "--branch", default=None)
    p_sync.add_argument("-r", "--remote", default=DEFAULT_REMOTE)
    p_sync.add_argument("-t", "--timeout", type=int, default=DEFAULT_TIMEOUT)
    p_sync.set_defaults(func=cmd_sync)

    # history
    p_history = sub.add_parser("history", help="Historique des commits")
    p_history.add_argument("-n", "--limit", type=int, default=20)
    p_history.set_defaults(func=cmd_history)

    # check
    p_check = sub.add_parser("check", help="Verifie l etat Git (HEAD, merge/rebase, conflits)")
    p_check.set_defaults(func=cmd_check)

    # untracked
    p_untracked = sub.add_parser("untracked", help="Liste et gere les fichiers non suivis (??)")
    p_untracked.set_defaults(func=cmd_untracked)

    # exclude
    p_exclude = sub.add_parser(
        "exclude",
        help="Exclut des fichiers du repo distant (git rm --cached + .gitignore). Fichiers conserves en local.",
    )
    p_exclude.add_argument("files", nargs="*", help="Fichiers a exclure. Vide = mode interactif.")
    p_exclude.add_argument("--force", action="store_true", help="Pas de confirmation interactive")
    p_exclude.add_argument("--no-commit", action="store_true", help="Ne pas commit/push")
    p_exclude.add_argument("-m", "--message", default=None, help="Message de commit personnalise")
    p_exclude.add_argument("-t", "--timeout", type=int, default=DEFAULT_TIMEOUT)
    p_exclude.set_defaults(func=cmd_exclude)

    # backup
    p_backup = sub.add_parser("backup", help="Sauvegarde les fichiers suivis par Git")
    p_backup.add_argument("--backup-dir", default=None, help="Dossier de backup")
    p_backup.set_defaults(func=cmd_backup)

    # session-logs
    p_slogs = sub.add_parser("session-logs", help="Liste et affiche les logs de session CLI")
    p_slogs.add_argument("--all", action="store_true", help="Juste lister (pas d affichage interactif)")
    p_slogs.set_defaults(func=cmd_session_logs)

    # --- Commandes AI (integration Claude API optionnelle) ---

    # ai-commit : genere un message de commit via Claude
    p_ai_commit = sub.add_parser(
        "ai-commit",
        help="Genere un message de commit via Claude (analyse le diff)",
    )
    p_ai_commit.add_argument("--model", default=None, help="Modele Claude (defaut: claude-3-5-sonnet-20241022)")
    p_ai_commit.add_argument("--branch", "-b", default=None, help="Branche cible")
    p_ai_commit.add_argument("--apply", action="store_true", help="Appliquer le commit avec le message genere")
    p_ai_commit.add_argument("--push", action="store_true", help="Push apres commit (implique --apply)")
    p_ai_commit.add_argument("--yes", "-y", action="store_true", help="Pas de confirmation interactive (implique --apply)")
    p_ai_commit.add_argument("-r", "--remote", default=DEFAULT_REMOTE)
    p_ai_commit.add_argument("-t", "--timeout", type=int, default=DEFAULT_TIMEOUT)
    p_ai_commit.set_defaults(func=cmd_ai_commit)

    # ai-resolve : propose une resolution pour un fichier en conflit
    p_ai_resolve = sub.add_parser(
        "ai-resolve",
        help="Propose une resolution pour un fichier en conflit git (marqueurs <<<<<<< ======= >>>>>>>)",
    )
    p_ai_resolve.add_argument("file", help="Chemin du fichier en conflit")
    p_ai_resolve.add_argument("--model", default=None, help="Modele Claude (defaut: claude-3-opus-20240229 pour conflits complexes)")
    p_ai_resolve.add_argument("--apply", action="store_true", help="Appliquer la resolution dans le fichier")
    p_ai_resolve.add_argument("--stage", action="store_true", help="Stage le fichier resolu (implique --apply)")
    p_ai_resolve.add_argument("--yes", "-y", action="store_true", help="Pas de confirmation interactive (implique --apply)")
    p_ai_resolve.set_defaults(func=cmd_ai_resolve)

    # ai-summary : resume les N derniers commits
    p_ai_summary = sub.add_parser(
        "ai-summary",
        help="Resume les N derniers commits via Claude",
    )
    p_ai_summary.add_argument("-n", "--limit", type=int, default=10, help="Nombre de commits a resumer (defaut: 10)")
    p_ai_summary.add_argument("--model", default=None, help="Modele Claude (defaut: claude-3-5-haiku-20241022 pour rapidite)")
    p_ai_summary.set_defaults(func=cmd_ai_summary)

    # ai-status : statut de l integration Claude
    p_ai_status = sub.add_parser(
        "ai-status",
        help="Affiche le statut de l integration Claude API (SDK + cle API)",
    )
    p_ai_status.set_defaults(func=cmd_ai_status)

    return parser


# ============================================================================
# Menu interactif
# ============================================================================

def _clear_screen() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def _print_menu() -> None:
    _clear_screen()
    print(f"\nautogit v{__version__} - Menu interactif")
    print(f"Depot : {_safe_cwd()}")
    print("--- Operations Git ---")
    print("1) Status (etat du depot)")
    print("2) Ready (verifier que le depot est pret)")
    print("3) Branches (lister les branches)")
    print("4) Commit (creer un commit)")
    print("5) Push (pousser vers le remote)")
    print("6) Sync = commit + push (sequence canonique)")
    print("7) History (historique des commits)")
    print("--- Operations locales ---")
    print("8) Check (verifier etat Git : merge/rebase/conflits)")
    print("9) Untracked (gerer les fichiers non suivis ??)")
    print("10) Exclude (exclure fichiers du repo distant, conserves en local)")
    print("11) Backup (sauvegarder fichiers suivis)")
    print("12) Session logs (logs de session CLI)")
    print("--- Divers ---")
    print("13) Info (config)")
    print("14) Quitter\n")


def _safe_cwd() -> str:
    try:
        return str(Path.cwd())
    except Exception:
        return "?"


def _make_args(**kwargs) -> argparse.Namespace:
    """Construit un Namespace avec les defaults + surcharges."""
    base = {
        "json": False,
        "cwd": None,
        "timeout": DEFAULT_TIMEOUT,
        "remote": DEFAULT_REMOTE,
        "auto": False,
        "auto_message": None,
        "name": None,
        "create": False,
        "message": None,
        "branch": None,
        "limit": 20,
        "force": False,
        "backup_dir": None,
        "all": False,
        "files": [],
        "no_commit": False,
    }
    base.update(kwargs)
    return argparse.Namespace(**base)


def _menu_info() -> None:
    print(f"\nautogit CLI v{__version__} - Info")
    print(f"Depot courant     : {_safe_cwd()}")
    print(f"Remote par defaut : {DEFAULT_REMOTE}")
    print(f"Timeout par defaut: {DEFAULT_TIMEOUT}s")
    print(f"Logs session      : ~/.autogit/logs/ (override: AUTOGIT_LOG_DIR)")
    print(f"\nUsage CLI direct :")
    print(f"  autogit status")
    print(f'  autogit sync -m "message"')
    print(f"  autogit --json history -n 5")
    print(f"  autogit --auto")
    input("\nEntree pour revenir au menu...")


def interactive_menu() -> int:
    """Menu interactif lance quand la CLI est appelee sans sous-commande."""
    while True:
        _print_menu()
        try:
            choice = input("Choix [1-14] : ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        try:
            if choice == "1":
                cmd_status(_make_args())
                input("\nEntree pour revenir au menu...")
            elif choice == "2":
                cmd_ready(_make_args())
                input("\nEntree pour revenir au menu...")
            elif choice == "3":
                cmd_branches(_make_args())
                input("\nEntree pour revenir au menu...")
            elif choice == "4":
                msg = input("Message de commit : ").strip()
                if not msg:
                    input("Message vide - operation annulee. Entree pour revenir...")
                    continue
                branch = input("Branche (vide = courante) : ").strip() or None
                cmd_commit(_make_args(message=msg, branch=branch))
                input("\nEntree pour revenir au menu...")
            elif choice == "5":
                branch = input("Branche (vide = courante) : ").strip() or None
                cmd_push(_make_args(branch=branch))
                input("\nEntree pour revenir au menu...")
            elif choice == "6":
                msg = input("Message de commit : ").strip()
                if not msg:
                    input("Message vide - operation annulee. Entree pour revenir...")
                    continue
                branch = input("Branche (vide = courante) : ").strip() or None
                cmd_sync(_make_args(message=msg, branch=branch))
                input("\nEntree pour revenir au menu...")
            elif choice == "7":
                n = input("Nombre de commits (defaut 20) : ").strip()
                limit = int(n) if n.isdigit() else 20
                cmd_history(_make_args(limit=limit))
                input("\nEntree pour revenir au menu...")
            elif choice == "8":
                cmd_check(_make_args())
                input("\nEntree pour revenir au menu...")
            elif choice == "9":
                cmd_untracked(_make_args())
                input("\nEntree pour revenir au menu...")
            elif choice == "10":
                cmd_exclude(_make_args())
                input("\nEntree pour revenir au menu...")
            elif choice == "11":
                cmd_backup(_make_args())
                input("\nEntree pour revenir au menu...")
            elif choice == "12":
                cmd_session_logs(_make_args())
                input("\nEntree pour revenir au menu...")
            elif choice == "13":
                _menu_info()
            elif choice == "14":
                return 0
            else:
                print("Choix invalide")
                input("\nEntree pour revenir au menu...")
        except SystemExit as e:
            input(f"\nErreur - Entree pour revenir au menu...")
        except Exception as e:
            input(f"\nErreur inattendue : {e}. Entree pour revenir au menu...")


# ============================================================================
# Mode auto (cron-friendly)
# ============================================================================

def _run_auto_mode(args: argparse.Namespace) -> int:
    """Mode auto : commit+push non-interactif.

    Sequence :
    1. Verifier etat Git (refuse si merge/rebase/conflits)
    2. Message auto-genere si non fourni : 'patch YYYYMMDD_HHMMSS'
    3. sync (commit + push)
    4. Log dans session log
    """
    log_file = session_log.get_log_file_path()
    session_log.log_session(log_file, "ACTION: mode auto (commit+push)")

    cwd = _get_cwd(args)

    # 1. Verifier etat Git
    if not git_ops.check_git_state(cwd=cwd, verbose=False):
        err("Mode auto refuse : etat Git dangereux (merge/rebase/conflits).")
        session_log.log_session(log_file, "ABORT: etat Git dangereux")
        return 1

    # 2. Message auto
    message = args.auto_message or f"patch {datetime.now().strftime('%Y%m%d_%H%M%S')}"
    session_log.log_session(log_file, f"Message: {message}")

    # 3. sync
    result = git_ops.sync(
        message=message,
        branch=None,
        remote=DEFAULT_REMOTE,
        cwd=cwd,
        timeout=args.timeout,
    )

    # 4. Log resultat
    if result.get("success"):
        commit_hash = result.get("commit_hash", "?")
        if isinstance(commit_hash, str) and commit_hash:
            commit_hash = commit_hash[:8]
        ok(f"Auto sync OK : commit {commit_hash}")
        session_log.log_session(log_file, f"OK commit {commit_hash}")
        return 0
    err(f"Auto sync echec : {result.get('error', result)}")
    session_log.log_session(log_file, f"ECHEC: {result}")
    return 1


# ============================================================================
# Entry point
# ============================================================================

def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    # Mode auto : commit+push non-interactif (prioritaire sur tout)
    if getattr(args, "auto", False):
        return _run_auto_mode(args)

    # Si pas de sous-commande -> menu interactif
    if not getattr(args, "command", None):
        return interactive_menu()

    # Mode CLI direct : execute la sous-commande
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())