"""Integration Claude API optionnelle pour autogit.

Ce module fournit 3 fonctionnalites AI pour le concours Anthropic :
1. generate_commit_message(diff) -- analyse un diff git et genere un message
   de commit au format conventionnel (feat/fix/docs/refactor/...).
2. resolve_conflicts(file_path) -- lit un fichier en conflit (marqueurs
   <<<<<<< ======= >>>>>>>) et propose une resolution.
3. summarize_changes(commits) -- resume les N derniers commits en prose
   naturelle.

SECURITE :
- Aucune dependance obligatoire. Le SDK anthropic est importe en lazy.
- Si anthropic n est pas installe : message clair + instruction d install.
- Si ANTHROPIC_API_KEY n est pas definie : message clair.
- Aucune donnee sensible n est envoyee a Claude (seulement diffs et commits).
- L utilisateur doit explicitement appeler les commandes --ai-* (jamais auto).

Installation :
    pip install autogit[ai]   # installe anthropic>=0.39.0

Configuration :
    export ANTHROPIC_API_KEY=sk-ant-...

Modeles recommandes :
- claude-sonnet-4-6 (defaut) : bon rapport qualite/prix pour commits
- claude-haiku-4-5 : plus rapide, moins cher, OK pour summaries
- claude-opus-4-6 : meilleure qualite pour resolutions de conflits
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional


# Modele par defaut -- bon rapport qualite/prix pour la plupart des usages
DEFAULT_MODEL = "claude-sonnet-4-6"

# Limite de tokens pour les inputs (evite de saturer le contexte)
MAX_DIFF_TOKENS = 8000   # ~32K chars, suffisant pour la plupart des diffs
MAX_COMMITS_TOKENS = 4000


class ClaudeNotAvailableError(Exception):
    """Levee quand le SDK anthropic n est pas installe ou la cle API absente."""


def _get_client(model: str = DEFAULT_MODEL) -> Any:
    """Cree un client Anthropic. Lazy import pour garder autogit standalone.

    Leve ClaudeNotAvailableError avec un message actionnable si :
    - Le paquet anthropic n est pas installe
    - ANTHROPIC_API_KEY n est pas definie
    """
    try:
        import anthropic  # type: ignore
    except ImportError as exc:
        raise ClaudeNotAvailableError(
            "Le paquet 'anthropic' n est pas installe.\n"
            "Installation : pip install autogit[ai]\n"
            "Ou           : pip install anthropic>=0.39.0"
        ) from exc

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise ClaudeNotAvailableError(
            "La variable d environnement ANTHROPIC_API_KEY n est pas definie.\n"
            "Obtenez une cle sur https://console.anthropic.com/\n"
            "Puis : export ANTHROPIC_API_KEY=sk-ant-..."
        )

    return anthropic.Anthropic(api_key=api_key)


def _truncate(text: str, max_chars: int) -> str:
    """Tronque un texte trop long en gardant le debut + indicateur de troncature."""
    if len(text) <= max_chars:
        return text
    half = max_chars // 2
    return (
        text[:half]
        + f"\n\n[... troncature : {len(text) - max_chars} caracteres supprimes ...]\n\n"
        + text[-half:]
    )


# ============================================================================
# 1. generate_commit_message
# ============================================================================

def generate_commit_message(
    diff: str,
    model: str = DEFAULT_MODEL,
    max_tokens: int = 200,
) -> str:
    """Genere un message de commit conventionnel depuis un diff git.

    Args:
        diff: Sortie de `git diff` (staged ou unstaged).
        model: Modele Claude a utiliser.
        max_tokens: Tokens max pour la reponse (200 = ~1 ligne de commit).

    Returns:
        Message de commit au format conventionnel :
            type(scope): description courte

        type in {feat, fix, docs, style, refactor, perf, test, chore, ci, build}

    Raises:
        ClaudeNotAvailableError: SDK absent ou cle API manquante.
    """
    if not diff or not diff.strip():
        return "chore: empty commit (no changes)"

    client = _get_client(model)
    truncated_diff = _truncate(diff, MAX_DIFF_TOKENS * 4)  # ~4 chars/token

    prompt = f"""Analyse le diff git suivant et genere un message de commit au format conventionnel.

Format OBLIGATOIRE : type(scope): description

Types valides (choisir le plus pertinent) :
- feat     : nouvelle fonctionnalite
- fix      : correction de bug
- docs     : documentation uniquement
- style    : formatage, points-virgules manquants, etc. (pas de changement de code)
- refactor : refactoring sans changement de comportement
- perf     : amelioration de performance
- test     : ajout ou correction de tests
- chore    : taches de maintenance (deps, config, etc.)
- ci       : changes CI
- build    : changes build system

Regles :
- Une seule ligne, moins de 72 caracteres pour la description
- Le scope est optionnel (ex: "fix: ..." sans scope est valide)
- Description en minuscules, pas de point final
- Reponds UNIQUEMENT avec le message de commit, sans introduction ni explication

Diff git :
```diff
{truncated_diff}
```

Message de commit :"""

    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )

    # Extraire le texte de la reponse
    text_blocks = [b.text for b in response.content if hasattr(b, "text")]
    message = "".join(text_blocks).strip()

    # Nettoyer : si Claude a ajoute des quotes ou un prefixe, les retirer
    message = message.strip("`").strip('"').strip("'")
    # Garder seulement la premiere ligne (au cas ou Claude ait ajoute des details)
    message = message.split("\n")[0].strip()

    return message


# ============================================================================
# 2. resolve_conflicts
# ============================================================================

def resolve_conflicts(
    file_path: str,
    model: str = "claude-opus-4-6",
    max_tokens: int = 2000,
) -> Dict[str, Any]:
    """Propose une resolution pour un fichier en conflit git.

    Args:
        file_path: Chemin du fichier contenant des marqueurs de conflit
                   (<<<<<<< ======= >>>>>>>).
        model: Modele Claude (opus recommande pour les conflits complexes).
        max_tokens: Tokens max pour la reponse.

    Returns:
        Dict avec :
        - resolved_content : contenu fusionne sans marqueurs
        - explanation : raisonnement de Claude
        - model : modele utilise
        - usage : stats de tokens

    Raises:
        ClaudeNotAvailableError: SDK absent ou cle API manquante.
        FileNotFoundError: fichier introuvable.
        ValueError: fichier sans marqueurs de conflit.
    """
    from pathlib import Path

    p = Path(file_path)
    if not p.exists():
        raise FileNotFoundError(f"Fichier introuvable : {file_path}")

    content = p.read_text(encoding="utf-8", errors="replace")

    # Verifier la presence de marqueurs de conflit
    if "<<<<<<<" not in content or "=======" not in content or ">>>>>>>" not in content:
        raise ValueError(
            f"Le fichier {file_path} ne contient pas de marqueurs de conflit git "
            "(<<<<<<< ======= >>>>>>>)."
        )

    client = _get_client(model)

    prompt = f"""Tu es un expert en resolution de conflits git. Le fichier suivant contient
des marqueurs de conflit (<<<<<<< HEAD / ======= / >>>>>>> branch).

Ton role :
1. Analyser les deux versions (HEAD et branche entrante)
2. Comprendre l intention de chaque modification
3. Produire une version fusionnee qui preserve les intentions des deux cotes
4. Si les deux versions sont incompatibles, choisir la plus pertinente et expliquer

Reponds en JSON valide avec ce schema exact :
{{
  "resolved_content": "<contenu fusionne sans marqueurs>",
  "explanation": "<raisonnement court, 1-3 phrases>"
}}

IMPORTANT :
- Le contenu resolu ne doit PLUS contenir aucun marqueur <<<<<<< ======= >>>>>>>
- Preserve les indentations et le formatage original
- Si le conflit est purement stylistique, choisis la version HEAD

Fichier en conflit :
```
{content}
```

Reponse JSON :"""

    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )

    text_blocks = [b.text for b in response.content if hasattr(b, "text")]
    raw_response = "".join(text_blocks).strip()

    # Parser le JSON (Claude peut wrapper dans des ```json ... ```)
    import json
    json_text = raw_response
    if json_text.startswith("```"):
        # Retirer les balises de code
        lines = json_text.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        json_text = "\n".join(lines)

    try:
        result = json.loads(json_text)
    except json.JSONDecodeError as e:
        # Si Claude n a pas respecte le format JSON, retourner brut
        return {
            "resolved_content": raw_response,
            "explanation": "Format JSON non respecte par Claude -- retour brut.",
            "model": model,
            "usage": {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens},
            "parse_error": str(e),
        }

    result["model"] = model
    result["usage"] = {
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
    }
    return result


# ============================================================================
# 3. summarize_changes
# ============================================================================

def summarize_changes(
    commits: List[str],
    model: str = "claude-haiku-4-5",
    max_tokens: int = 500,
) -> str:
    """Resume une liste de commits en prose naturelle.

    Args:
        commits: Liste de strings au format oneline ("hash message (decorate)").
        model: Modele Claude (haiku recommande pour les summaries rapides).
        max_tokens: Tokens max pour la reponse.

    Returns:
        Resume en 2-4 phrases, en prose naturelle.

    Raises:
        ClaudeNotAvailableError: SDK absent ou cle API manquante.
    """
    if not commits:
        return "Aucun commit a resumer."

    client = _get_client(model)

    commits_text = "\n".join(f"- {c}" for c in commits)
    commits_text = _truncate(commits_text, MAX_COMMITS_TOKENS * 4)

    prompt = f"""Resume les commits git suivants en 2-4 phrases de prose naturelle.

Commits :
{commits_text}

Instructions :
- Identifie les themes principaux (features, fixes, refactoring, etc.)
- Groupe les changements lies
- Sois concret : cite les noms de fichiers ou modules si pertinent
- Pas de listes a puces, juste des phrases
- Reponds en francais

Resume :"""

    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )

    text_blocks = [b.text for b in response.content if hasattr(b, "text")]
    return "".join(text_blocks).strip()


# ============================================================================
# Helper : verifier la disponibilite sans appeler l API
# ============================================================================

def is_available() -> bool:
    """Verifie si l integration Claude est disponible (SDK + cle API).

    Retourne True si :
    - Le paquet anthropic est installe
    - ANTHROPIC_API_KEY est definie et non vide

    N appelle PAS l API (pas de cout).
    """
    try:
        import anthropic  # type: ignore  # noqa: F401
    except ImportError:
        return False
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def status() -> Dict[str, Any]:
    """Retourne un diagnostic de l integration Claude.

    Utile pour la commande `autogit ai-status` (future) ou pour le debug.
    """
    try:
        import anthropic  # type: ignore
        sdk_version = getattr(anthropic, "__version__", "inconnue")
        sdk_installed = True
    except ImportError:
        sdk_version = None
        sdk_installed = False

    api_key_set = bool(os.environ.get("ANTHROPIC_API_KEY"))
    api_key_preview = None
    if api_key_set:
        key = os.environ["ANTHROPIC_API_KEY"]
        api_key_preview = key[:8] + "..." + key[-4:] if len(key) > 12 else "(trop court)"

    return {
        "sdk_installed": sdk_installed,
        "sdk_version": sdk_version,
        "api_key_set": api_key_set,
        "api_key_preview": api_key_preview,
        "default_model": DEFAULT_MODEL,
        "available": sdk_installed and api_key_set,
    }