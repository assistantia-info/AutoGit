# Changelog

Tous les changements notables de `autogit` sont documentés ici.
Format basé sur [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/),
versionnement [Semantic Versioning](https://semver.org/lang/fr/).

## [Unreleased]

### À venir
- Suite pytest complète (cible : 90% de couverture)
- GitHub Actions CI (lint, test, build wheel multi-OS)
- `ai-resolve --apply-all` (résoudre tous les conflits en une commande)
- Intégration `--ai-commit` au mode `--auto` (commit intelligent cron)
- Support multi-provider AI (OpenAI, Mistral, Ollama) via abstraction `LLMClient`

## [0.2.0] — 2026-06-29

### Ajouté
- **API HTTP optionnelle** pour pilotage LLM distant (`autogit/server.py`)
  - Serveur HTTP minimaliste basé sur `http.server` stdlib (aucune dépendance externe)
  - 6 endpoints REST : `GET /health`, `GET /status`, `GET /history`, `POST /commit`, `POST /push`, `POST /sync`
  - Authentification Bearer token via `AUTOGIT_API_TOKEN` env var
  - Comparaison token en temps constant (anti-timing-attack)
  - Support aussi `X-MCP-Token` header pour compatibilité Electra proxy MCP
  - Paramètre `cwd` optionnel dans le body pour piloter plusieurs dépôts
  - Sécurité héritée : toutes les opérations passent par `git_ops.run_git()` → `assert_no_local_deletion()`
  - Entry point `autogit-server` dans `pyproject.toml` (ou `python -m autogit.server`)
  - Mode non-authentifié autorisé en dev local (warning si `AUTOGIT_API_TOKEN` absent)
- **Extra `[server]`** dans `pyproject.toml` (vide, stdlib uniquement — préserve le principe zéro-dépendance obligatoire)
- **Section "Pilotage par IA"** dans README.md documentant les 2 modes :
  - Mode 1 : CLI subprocess (IA avec shell local)
  - Mode 2 : API HTTP (IA distante)
- **Section "Pourquoi autogit ?"** remplie dans README avec tableau comparatif vs `gh` / `git` nu

### Modifié
- Bump version `0.1.0` → `0.2.0`
- Description `pyproject.toml` étendue pour mentionner l'API HTTP
- Mots-clés `pyproject.toml` enrichis : `llm`, `ai`, `api`

### Cas d'usage documentés
- LLM cloud (GLM, Claude API) qui pousse periodiciquement son travail vers un repo via `POST /sync`
- Agent local avec bash qui invoque `autogit sync -m "..."` directement
- Pipeline CI/CD qui consulte `GET /status` en JSON pour décider de la suite

### Sécurité
- Aucune régression : `security.py` et `assert_no_local_deletion()` inchangés
- Le serveur HTTP ne peut pas être utilisé pour contourner la politique de sécurité
- Token obligatoire en production (warning si absent, mais fonctionne en dev)

### Compatibilité
- Python 3.8+ (aucun changement)
- Aucune dépendance externe ajoutée (`server` extra est vide, stdlib uniquement)
- Rétro-compatible : la CLI `autogit` continue de fonctionner à l'identique

## [0.1.0] — 2026-06-28

### Ajouté
- Extraction standalone depuis Electra (`tools/autogit_cli.py`, 1289 lignes)
- Package Python pur, zéro dépendance externe (stdlib uniquement)
- 8 modules : `__init__`, `__main__`, `cli`, `git_ops`, `security`, `formatters`, `colors`, `session_log`
- 14 commandes Git :
  - `status`, `ready`, `branches`, `branch`, `commit`, `push`, `sync`, `history`
  - `check` (HEAD détaché, merge/rebase/cherry-pick, conflits)
  - `untracked` (liste fichiers `??`, aucune suppression locale)
  - `exclude` (git rm --cached + .gitignore + commit + push, fichier conservé en local)
  - `backup` (sauvegarde fichiers suivis vers dossier daté)
  - `session-logs` (logs de session CLI)
- Mode `--auto` cron-friendly (commit + push non-interactif, message auto-généré)
- Menu interactif (14 options, lancé sans sous-commande)
- Sortie `--json` pour scripts et intégrations
- Flag `--cwd <path>` pour cibler un dépôt arbitraire
- Politique de sécurité absolue formalisée dans `security.py` :
  - `SecurityError` pour opérations interdites
  - `assert_no_local_deletion()` validant chaque commande git
  - `safe_exclude_workflow()` documentant le pattern `git rm --cached`
  - Liste explicite des opérations Python interdites (`os.unlink`, `shutil.rmtree`, etc.)
- Intégration Claude API optionnelle (`claude_integration.py`) :
  - `ai-commit` : génère un message de commit conventionnel depuis le diff
  - `ai-resolve` : propose une résolution JSON pour un fichier en conflit
  - `ai-summary` : résume les N derniers commits en prose naturelle
  - `ai-status` : diagnostic SDK + clé API sans appel réseau
  - Lazy import du SDK `anthropic` (dégradation gracieuse si absent)
  - Modèles par défaut adaptés : Sonnet (commits), Opus (conflits), Haiku (summaries)
  - Troncature intelligente (MAX_DIFF_TOKENS, MAX_COMMITS_TOKENS)
- Packaging `pyproject.toml` (hatchling, entry point `autogit=autogit.cli:main`)
- Licence MIT
- Logs de session dans `~/.autogit/logs/` (override `AUTOGIT_LOG_DIR`)
- Couleurs terminal cross-platform (ANSI + Windows VT, auto-désactivation si non-TTY)

### Sécurité
- `git clean` est interdit et lève `SecurityError`
- `git rm` sans `--cached` est interdit et lève `SecurityError`
- `exclude` remplace `clean` (paradigme non-destructif)
- Aucun `os.unlink`, `shutil.rmtree`, ou équivalent dans le code

### Tests
- Validation syntaxique `py_compile` sur les 9 modules
- Wheel généré avec succès sur Windows (6.5s) et Linux via `python -m build --wheel`
- Installation dans venv propre validée
- Tests fonctionnels : `status`, `branches`, `ready`, `check`, `history`, `untracked`, `commit`, `--json`
- Test sécurité `exclude` : fichier conservé sur disque, désindexé du repo, ajouté au `.gitignore`

### Documentation
- README.md complet (badges, exemples, doctrine sécurité, roadmap)
- Docstrings détaillées sur tous les modules et fonctions publiques
- CHANGELOG.md (ce fichier)

### Origine
Extrait d'Electra (session 20260628). La version Electra utilisait un service HTTP AutoGit (port 8002) ; la version standalone a été réécrite pour utiliser `subprocess` directement, supprimant toute dépendance réseau et toute import Electra.