"""Politique de securite absolue : la CLI ne supprime JAMAIS de fichiers locaux.

Doctrine (gravée session 20260628 Electra) :
- Aucun `git clean -fd`, aucun `unlink`, aucun `shutil.rmtree`
- `exclude` = `git rm --cached` + `.gitignore` + commit + push (fichier conserve en local)
- Toutes les operations de suppression portent UNIQUEMENT sur le repo distant Git

Ce module formalise la doctrine et fournit des helpers de validation.
Il est volontairement defensif : les operations interdites levent SecurityError
au lieu de contourner silencieusement.
"""

from __future__ import annotations

from typing import List


class SecurityError(Exception):
    """Levee quand une operation interdite par la politique securite est demandee."""


# Operations git destructives interdites (jamais executer)
FORBIDDEN_GIT_ARGS = {
    "clean",       # git clean -fd supprime des fichiers non suivils -- DESTRUCTIF
    "rm",          # git rm sans --cached supprime du disque -- DESTRUCTIF
                   # (git rm --cached est autorise : voir safe_exclude_workflow)
}

# Modules Python interdits dans les operations filesystem
FORBIDDEN_PYTHON_OPS = [
    "os.unlink",
    "os.remove",
    "shutil.rmtree",
    "pathlib.Path.unlink",
    "pathlib.Path.rmdir",
]


def assert_no_local_deletion(args_list: List[str]) -> None:
    """Valide qu'une liste d arguments git ne contient pas d operation destructive.

    Autorise : git rm --cached <file> (desindexe sans toucher au disque)
    Interdit : git rm <file> (supprime du disque), git clean -fd, etc.

    Leve SecurityError si une operation interdite est detectee.
    """
    if not args_list:
        return

    cmd = args_list[0]

    # git clean : toujours interdit (le flag -d supprime recursivement les
    # fichiers non suivis, meme avec -e exclude)
    if cmd == "clean":
        raise SecurityError(
            "git clean est INTERDIT : supprime des fichiers du disque local. "
            "Utiliser 'exclude' a la place (git rm --cached + .gitignore)."
        )

    # git rm sans --cached : supprime du disque
    if cmd == "rm":
        if "--cached" not in args_list:
            raise SecurityError(
                "git rm sans --cached est INTERDIT : supprime du disque local. "
                "Utiliser git rm --cached (desindexe sans toucher au disque) "
                "ou la commande 'exclude' de la CLI."
            )


def safe_exclude_workflow(files: List[str]) -> List[str]:
    """Documente le workflow securise d exclusion de fichiers du repo distant.

    Etapes (executees par git_ops, pas ici) :
    1. Pour chaque fichier : `git rm --cached <file>` (desindexe, fichier reste sur disque)
    2. Ajout des chemins au `.gitignore`
    3. `git commit -m "Exclusion de N fichier(s) du repo (conserves en local)"`
    4. `git push <remote> <branch>`

    Le fichier reste intact sur le disque local. Seul le repo distant est modifie.

    Args:
        files: Liste des chemins (relatifs a la racine du depot) a exclure.

    Returns:
        Liste des commandes git a executer (pour audit / log).
    """
    commands = []
    for f in files:
        commands.append(["rm", "--cached", "--", f])
    commands.append(["commit", "-m", f"Exclusion de {len(files)} fichier(s) du repo (conserves en local)"])
    return commands


def assert_safe_python_call(module: str, func: str) -> None:
    """Valide qu un appel Python n utilise pas une operation destructive.

    Utilise dans les tests pour verifier qu aucune partie du code n appelle
    os.unlink, shutil.rmtree, etc.
    """
    full = f"{module}.{func}" if module else func
    if full in FORBIDDEN_PYTHON_OPS:
        raise SecurityError(
            f"{full} est INTERDIT : supprime des fichiers du disque local. "
            "La CLI autogit ne supprime jamais de fichiers locaux."
        )