"""Operations Git via subprocess direct (standalone, aucune API HTTP).

Toutes les fonctions retournent des dicts au format compatible avec les
formatters de `autogit.formatters`. C est l unique difference majeure vs la
version Electra qui deleguait commit/push/sync a l API HTTP AutoGit (:8002).

Securite absolue :
- Aucune operation destructive (clean -fd, rm sans --cached, unlink, rmtree)
- Toutes les operations passent par `run_git` qui valide la politique securite
- `exclude` = git rm --cached + .gitignore + commit + push (fichier conserve en local)

Extraction : tools/autogit_cli.py lignes 309-391 (helpers locaux) +
reimplementation des handlers API HTTP en appels subprocess directs.
"""

from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from autogit.colors import err, info, ok, warn
from autogit.security import SecurityError, assert_no_local_deletion


DEFAULT_REMOTE = "origin"
DEFAULT_TIMEOUT = 60


# ============================================================================
# Low-level : execution git subprocess
# ============================================================================

def run_git(
    args_list: List[str],
    cwd: Optional[Path] = None,
    timeout: int = 30,
) -> Tuple[int, str, str]:
    """Execute git en local. Retourne (returncode, stdout, stderr).

    Valide la politique securite avant execution (SecurityError si operation
    destructive demandee). Ne leve jamais d exception pour les erreurs git
    classiques (returncode != 0) -- renvoie le tuple pour traitement amont.
    """
    # Valider la politique securite avant toute execution
    assert_no_local_deletion(args_list)

    cwd_str = str(cwd) if cwd else None
    try:
        r = subprocess.run(
            ["git", *args_list],
            cwd=cwd_str,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        return r.returncode, r.stdout or "", r.stderr or ""
    except FileNotFoundError:
        return -1, "", "git non trouve dans le PATH"
    except subprocess.TimeoutExpired:
        return -2, "", f"timeout apres {timeout}s"


# ============================================================================
# Etat du depot
# ============================================================================

def check_git_state(cwd: Optional[Path] = None, verbose: bool = True) -> bool:
    """Verifie l etat Git : HEAD detache, merge/rebase/cherry-pick, conflits.

    Retourne True si l etat est sain (commit/push autorises), False sinon.
    """
    # HEAD detache
    rc, symbolic_ref, _ = run_git(["symbolic-ref", "-q", "HEAD"], cwd=cwd, timeout=10)
    if rc != 0 or not symbolic_ref.strip():
        if verbose:
            warn("HEAD detache detecte. Aucun commit/push ne sera autorise.")
        return False

    # Signes de merge/rebase/cherry-pick en cours
    git_dir = (cwd or Path.cwd()) / ".git"
    danger_flags: List[str] = []
    if (git_dir / "MERGE_HEAD").exists():
        danger_flags.append("merge en cours (MERGE_HEAD)")
    if (git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists():
        danger_flags.append("rebase en cours")
    if (git_dir / "CHERRY_PICK_HEAD").exists():
        danger_flags.append("cherry-pick en cours")

    # Conflits (fichiers en UU)
    rc, status_out, _ = run_git(["status", "--porcelain"], cwd=cwd, timeout=10)
    has_conflicts = any(line.startswith("UU ") for line in status_out.splitlines())
    if has_conflicts:
        danger_flags.append("conflits detectes (fichiers en UU)")

    if danger_flags:
        if verbose:
            for f in danger_flags:
                warn(f"  - {f}")
            err("Etat Git dangereux. Resoudre l etat du depot avant commit/push.")
        return False

    if verbose:
        ok("Etat Git sain (pas de merge/rebase/cherry-pick/conflits).")
    return True


def get_untracked_files(cwd: Optional[Path] = None) -> List[str]:
    """Retourne la liste des fichiers non suivis (??)."""
    rc, out, _ = run_git(["status", "--porcelain"], cwd=cwd, timeout=10)
    if rc != 0:
        return []
    untracked = []
    for line in out.splitlines():
        if line.startswith("?? "):
            untracked.append(line[3:].strip())
    return untracked


def get_tracked_files(cwd: Optional[Path] = None) -> List[str]:
    """Retourne la liste des fichiers suivis par Git (git ls-files)."""
    rc, out, _ = run_git(["ls-files"], cwd=cwd, timeout=30)
    if rc != 0:
        return []
    return [line.strip() for line in out.splitlines() if line.strip()]


# ============================================================================
# Operations Git haut-niveau (replacements de l API HTTP AutoGit)
# ============================================================================

def status(cwd: Optional[Path] = None, remote: str = DEFAULT_REMOTE) -> Dict[str, Any]:
    """Equivalent de GET /autogit/status.

    Retourne {current_branch, has_changes, status, last_commit}.
    """
    # Branche courante
    rc, branch_out, _ = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd, timeout=10)
    current_branch = branch_out.strip() if rc == 0 else "(detached HEAD)"

    # Status porcelain (fichiers modifies)
    rc, status_out, _ = run_git(["status", "--porcelain"], cwd=cwd, timeout=10)
    status_output = status_out.strip()
    has_changes = bool(status_output)

    # Dernier commit (oneline)
    rc, last_out, _ = run_git(["log", "-1", "--oneline"], cwd=cwd, timeout=10)
    last_commit = last_out.strip() if rc == 0 else ""

    return {
        "current_branch": current_branch,
        "has_changes": has_changes,
        "status": status_output,
        "last_commit": last_commit,
    }


def ready(cwd: Optional[Path] = None, remote: str = DEFAULT_REMOTE) -> Dict[str, Any]:
    """Equivalent de GET /ready. Verifie qu on est dans un repo Git sain."""
    rc, _, _ = run_git(["rev-parse", "--is-inside-work-tree"], cwd=cwd, timeout=10)
    if rc != 0:
        return {"ready": False, "error": "pas un depot git"}
    rc, branch_out, _ = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd, timeout=10)
    branch = branch_out.strip() if rc == 0 else "?"
    return {"ready": True, "branch": branch, "provider": "subprocess"}


def branches(cwd: Optional[Path] = None) -> Dict[str, Any]:
    """Equivalent de GET /autogit/branches.

    Retourne {branches, current}.
    """
    rc, out, _ = run_git(["branch", "--list"], cwd=cwd, timeout=10)
    if rc != 0:
        return {"branches": [], "current": "(detached HEAD)"}

    branch_list: List[str] = []
    current = "(detached HEAD)"
    for line in out.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("* "):
            current = stripped[2:].strip()
            branch_list.append(current)
        else:
            branch_list.append(stripped)

    return {"branches": branch_list, "current": current}


def branch(
    name: str,
    create: bool = False,
    cwd: Optional[Path] = None,
) -> Dict[str, Any]:
    """Equivalent de POST /autogit/branch.

    Si create=True : git checkout -b <name>.
    Sinon : git checkout <name>.
    """
    if not name:
        return {"success": False, "error": "nom de branche manquant"}

    if create:
        rc, out, err_msg = run_git(["checkout", "-b", name], cwd=cwd, timeout=15)
    else:
        rc, out, err_msg = run_git(["checkout", name], cwd=cwd, timeout=15)

    if rc != 0:
        return {"success": False, "error": err_msg.strip() or "echec checkout"}
    return {"success": True, "branch": name, "message": out.strip()}


def commit(
    message: str,
    branch: Optional[str] = None,
    cwd: Optional[Path] = None,
) -> Dict[str, Any]:
    """Equivalent de POST /autogit/commit.

    Effectue `git commit -m <message>`. Si `branch` est specifie et different
    de la branche courante, fait un checkout avant.
    """
    if not message:
        return {"success": False, "error": "message manquant"}

    # Checkout si branche specifiee
    current = ""
    if branch:
        rc, current_out, _ = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd, timeout=10)
        current = current_out.strip()
        if branch != current:
            rc, _, err_msg = run_git(["checkout", branch], cwd=cwd, timeout=15)
            if rc != 0:
                return {"success": False, "error": f"checkout {branch}: {err_msg.strip()}"}

    # Stage tous les fichiers modifies et non suivis (comportement save_session.ps1)
    run_git(["add", "-A"], cwd=cwd, timeout=30)

    # Commit
    rc, out, err_msg = run_git(["commit", "-m", message], cwd=cwd, timeout=30)
    if rc != 0:
        # Pas de changement a committer = returncode 1 avec message "nothing to commit"
        if "nothing to commit" in out or "nothing to commit" in err_msg:
            return {"success": True, "commit_hash": "", "branch": current or "(current)", "message": message, "note": "nothing to commit"}
        return {"success": False, "error": err_msg.strip() or out.strip()}

    # Extraire le hash du commit
    rc, hash_out, _ = run_git(["rev-parse", "HEAD"], cwd=cwd, timeout=10)
    commit_hash = hash_out.strip() if rc == 0 else ""

    if not current:
        rc, current_out, _ = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd, timeout=10)
        current = current_out.strip()

    return {
        "success": True,
        "commit_hash": commit_hash,
        "branch": current,
        "message": message,
    }


def push(
    branch: Optional[str] = None,
    remote: str = DEFAULT_REMOTE,
    cwd: Optional[Path] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> Dict[str, Any]:
    """Equivalent de POST /autogit/push."""
    # Branche courante si non specifiee
    if not branch:
        rc, branch_out, _ = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd, timeout=10)
        branch = branch_out.strip()

    rc, out, err_msg = run_git(["push", remote, branch], cwd=cwd, timeout=timeout)
    if rc != 0:
        return {"success": False, "error": err_msg.strip() or out.strip(), "branch": branch}
    return {"success": True, "branch": branch, "pushed": True}


def sync(
    message: str,
    branch: Optional[str] = None,
    remote: str = DEFAULT_REMOTE,
    cwd: Optional[Path] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> Dict[str, Any]:
    """Equivalent de POST /autogit/commit_and_push. Sequence canonique."""
    # 1. Verifier l etat Git (refuse si merge/rebase/conflits)
    if not check_git_state(cwd=cwd, verbose=False):
        return {"success": False, "error": "etat git dangereux (merge/rebase/conflits)"}

    # 2. Commit
    commit_result = commit(message=message, branch=branch, cwd=cwd)
    if not commit_result.get("success"):
        return commit_result

    # 3. Push
    push_branch = branch or commit_result.get("branch")
    push_result = push(branch=push_branch, remote=remote, cwd=cwd, timeout=timeout)
    if not push_result.get("success"):
        # Le commit a reussi mais le push a echoue -- on garde le hash
        commit_result["pushed"] = False
        commit_result["push_error"] = push_result.get("error", "echec push")
        return commit_result

    commit_result["pushed"] = True
    return commit_result


def history(limit: int = 20, cwd: Optional[Path] = None) -> Dict[str, Any]:
    """Equivalent de GET /autogit/history.

    Retourne {commits: [strings oneline], count}.
    """
    rc, out, _ = run_git(["log", f"-{limit}", "--oneline", "--decorate"], cwd=cwd, timeout=15)
    if rc != 0:
        return {"commits": [], "count": 0}
    commits = [line.strip() for line in out.splitlines() if line.strip()]
    return {"commits": commits, "count": len(commits)}


# ============================================================================
# Exclude (securise, fichier conserve en local)
# ============================================================================

def exclude(
    files: List[str],
    cwd: Optional[Path] = None,
    remote: str = DEFAULT_REMOTE,
    no_commit: bool = False,
    custom_message: Optional[str] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> Dict[str, Any]:
    """Exclut des fichiers du repo distant SANS toucher au disque local.

    Etapes :
    1. Pour chaque fichier : git rm --cached (desindexe, fichier reste sur disque)
    2. Ajout au .gitignore
    3. Commit + push (sauf si no_commit=True)

    Le fichier reste intact sur le disque local. Seul le repo distant est modifie.
    """
    if not files:
        return {"success": False, "error": "aucun fichier a exclure"}

    excluded: List[str] = []
    errors: List[str] = []

    for f in files:
        rc, out, err_msg = run_git(["rm", "--cached", "--", f], cwd=cwd, timeout=10)
        if rc != 0:
            errors.append(f"git rm --cached {f}: {err_msg.strip()}")
        else:
            excluded.append(f)

    # Ajout au .gitignore
    if excluded:
        gitignore_path = (cwd or Path.cwd()) / ".gitignore"
        try:
            existing = gitignore_path.read_text(encoding="utf-8") if gitignore_path.exists() else ""
        except Exception:
            existing = ""
        addition = "\n# Auto-exclus par autogit le " + datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "\n"
        addition += "\n".join(excluded) + "\n"
        try:
            gitignore_path.write_text(existing + addition, encoding="utf-8")
        except Exception as e:
            errors.append(f"ecriture .gitignore: {e}")

    # Commit + push
    if excluded and not no_commit:
        msg = custom_message or f"Exclusion de {len(excluded)} fichier(s) du repo (conserves en local)"
        result = sync(message=msg, remote=remote, cwd=cwd, timeout=timeout)
        if not result.get("success"):
            errors.append(f"commit/push: {result.get('error', 'echec')}")

    return {
        "success": len(errors) == 0,
        "excluded": excluded,
        "errors": errors,
    }


# ============================================================================
# Backup (local, copies)
# ============================================================================

def backup(
    backup_dir: Optional[Path] = None,
    cwd: Optional[Path] = None,
) -> Dict[str, Any]:
    """Sauvegarde les fichiers suivis par Git dans un dossier date.

    Reproduit save_session.ps1 Backup-Files.
    """
    import shutil

    project_root = cwd or Path.cwd()
    backup_root = backup_dir or (project_root / ".autogit_backups")
    backup_root.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = backup_root / f"session_{timestamp}"
    session_dir.mkdir(parents=True, exist_ok=True)

    files = get_tracked_files(cwd=cwd)
    if not files:
        return {"success": False, "error": "aucun fichier suivi par git"}

    copied = 0
    missing = 0
    for rel_path in files:
        src = project_root / rel_path
        dst = session_dir / rel_path
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1
        else:
            missing += 1

    return {
        "success": True,
        "backup_dir": str(session_dir),
        "copied": copied,
        "missing": missing,
    }