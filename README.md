# autogit

> **La seule CLI Git où il est techniquement impossible de supprimer un fichier local par erreur.**

[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![OS: Windows|Linux|macOS](https://img.shields.io/badge/OS-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey.svg)](#)
[![Built with Electra](https://img.shields.io/badge/built%20with-Electra-6A0DAD.svg)](https://github.com/assistantia-info)

> Extrait d'[Electra](https://github.com/assistantia-info) — un système IA agentique auto-évolutif, LLM-agnostique.
> Conçu par un non-codeur. Aucune ligne de code écrite manuellement.

---

## Le problème que tout développeur a vécu

```bash
$ git clean -fd
Removing my-important-file.py   # ← parti. Pour toujours.
```

Une faute de frappe, un script automatisé mal écrit, un alias trop agressif. Des heures de travail supprimées en une commande. Les CLI Git classiques (`gh`, `git-extras`, `hub`) exposent ces commandes destructives **sans aucun garde-fou**.

## La solution : sécurité enforced au niveau du code

`autogit` ne repose pas sur de la documentation ou des conventions. La protection est **physiquement dans le code** :

```python
# security.py — appelé avant CHAQUE commande git
assert_no_local_deletion(["clean", "-fd"])   # → SecurityError, non exécuté
assert_no_local_deletion(["rm", "file.py"])  # → SecurityError, non exécuté
assert_no_local_deletion(["rm", "--cached", "file.py"])  # → OK (désindexe seulement)
```

`run_git()` valide chaque commande avant de lancer le subprocess. **Il est impossible de contourner cette politique sans modifier le code source.** Ni par erreur, ni par automatisation, ni par script tiers.

### Ce que ça change concrètement

| Opération | Git natif | autogit |
|-----------|-----------|---------|
| `git clean -fd` | Supprime les fichiers du disque | `SecurityError` — refusé |
| `git rm file.py` | Supprime du disque + du repo | `SecurityError` — refusé |
| Exclure un fichier du repo | Risque de suppression | `exclude` : `git rm --cached` + `.gitignore` — **fichier intact** |
| Script cron mal configuré | Peut tout effacer | Impossible — la garde est dans le code |

### Origine réelle

Cette politique est née d'un incident survenu pendant le développement d'[Electra](https://github.com/assistantia-info) : `git clean -fd` a supprimé par **deux fois** un fichier critique non suivi. Deux restaurations manuelles plus tard, `security.py` et `assert_no_local_deletion()` ont été écrits. `autogit` est l'extraction standalone de cette solution.

---

## Intégration Claude API (optionnel)

`autogit` intègre nativement Claude pour les workflows AI-assisted :

```bash
pip install autogit[ai]
export ANTHROPIC_API_KEY=sk-ant-...

autogit ai-commit          # génère un message de commit conventionnel depuis le diff
autogit ai-resolve file.py # propose une résolution pour un fichier en conflit
autogit ai-summary -n 20   # résume les 20 derniers commits en prose naturelle
```

**Dégradation gracieuse** : sans le SDK `anthropic` ou sans clé API, `autogit` reste pleinement fonctionnel pour les 14 commandes Git. Les commandes `ai-*` affichent un message d'aide clair, jamais de crash silencieux.

---

## Pourquoi autogit ?

### Alimenter un repo sans se casser la tête à maîtriser GitHub

`gh` est puissant mais exigeant : 80+ sous-commandes, authentification OAuth, workflows PR/issue/release, flags `--repo`/`--json`/`--template` à mémoriser. Pour beaucoup d'utilisateurs qui veulent juste **pousser du code régulièrement vers un dépôt distant**, c'est surdimensionné.

`autogit` propose l'inverse : le minimum vital pour garder un repo synchronisé, avec une courbe d'apprentissage de 2 minutes.

| Besoin quotidien | `gh` | `git` nu | `autogit` |
|------------------|------|----------|-----------|
| Commit + push en une commande | Complexe | 3 commandes (`add` + `commit` + `push`) | `autogit sync -m "..."` |
| Mode cron (auto-commit périodique) | Pas prévu | Script bash + cron | `autogit --auto` (natif) |
| Menu interactif (sans mémoriser) | Non | Non | `autogit` (lance le menu) |
| Exclure un fichier proprement | `gh` ne gère pas ça | `git rm --cached + .gitignore` (2 étapes, risque d'erreur) | `autogit exclude fichier` (1 commande, fichier conservé) |
| Provider lock-in | GitHub uniquement | Aucun (mais technique) | **Aucun** — GitHub, GitLab, Gitea, Forgejo, sourcehut, tout serveur git |

### Provider-agnostic par conception

`autogit` ne sait pas s'il parle à GitHub, GitLab, ou votre serveur git privé. Il ne fait que des appels `git` subprocess standards. Configurez votre remote une fois (`git remote add origin <url>`) et autogit s'occupe du reste.

**Aucune authentification à configurer dans autogit** : il délègue à git (SSH keys, credential helpers, tokens via `.gitconfig`). Vous utilisez déjà git ? autogit fonctionne immédiatement, zéro setup.

### Pilotage par IA — 2 modes

`autogit` est conçu pour être actionnable par une IA outillée (LLM avec accès shell ou HTTP). Deux modes de pilotage :

#### Mode 1 : CLI subprocess (IA avec shell local)

Si l'IA a accès à un shell sur la machine où vit le repo (ex: LLM dans un environnement d'exécution type Code Interpreter, agent local avec bash, terminal intégré), elle invoque directement la CLI :

```bash
# L'IA génère un message de commit pertinent et lance autogit
autogit sync -m "feat(api): add /health endpoint with Bearer auth"

# Ou en mode non-interactif pour les pipelines automatisés
autogit --auto --auto-message "chore: periodic sync $(date +%Y%m%d-%H%M)"
```

L'IA peut aussi consulter l'état avant de décider :
```bash
autogit status --json      # → JSON parsable pour décision
autogit history -n 5 --json
```

#### Mode 2 : API HTTP optionnelle (IA distante)

Pour piloter autogit depuis une machine distante (LLM cloud, service externe), activez l'API HTTP optionnelle :

```bash
# Installation avec extra [server] (aucune dépendance externe, stdlib uniquement)
pip install autogit[server]

# Lancement du serveur
export AUTOGIT_API_TOKEN="secret-token-here"  # Obligatoire en production
autogit-server --port 8002 --host 127.0.0.1
# ou : python -m autogit.server --port 8002
```

L'IA distante appelle les endpoints REST :

```bash
# Vérifier que le serveur est en ligne
curl -H "Authorization: Bearer $TOKEN" http://localhost:8002/health
# → {"status": "ok", "version": "0.2.0", "service": "autogit-server"}

# Consulter l'état du dépôt
curl -H "Authorization: Bearer $TOKEN" http://localhost:8002/status

# Commit + push en une requête
curl -X POST -H "Authorization: Bearer $TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"message": "feat: nouvelle fonctionnalite"}' \
     http://localhost:8002/sync
```

**Endpoints disponibles** :

| Méthode | Chemin | Corps / Query | Effet |
|---------|--------|---------------|-------|
| `GET` | `/health` | — | Healthcheck (version, statut) |
| `GET` | `/status` | — | État du dépôt (branche, fichiers modifiés, dernier commit) |
| `GET` | `/history` | `?limit=20` | Historique des commits |
| `POST` | `/commit` | `{"message": "...", "branch": null}` | Commit |
| `POST` | `/push` | `{"branch": null, "remote": "origin"}` | Push |
| `POST` | `/sync` | `{"message": "...", "branch": null}` | Commit + push |

**Sécurité héritée** : toutes les opérations HTTP passent par `git_ops.run_git()` qui valide la politique `assert_no_local_deletion()`. Aucune opération destructive n'est exposée — pas de `clean`, pas de `rm` sans `--cached`. Le token est comparé en temps constant (anti-timing-attack).

**Cas d'usage typique** : un LLM cloud (ex: GLM, Claude API) travaille sur du code et veut periodically pousser ses changements vers un repo sans avoir à gérer git lui-même. Il lui suffit d'envoyer un POST `/sync` avec un message de commit pertinent — le repo est à jour.

## Installation

### Depuis PyPI (à venir)

```bash
pip install autogit
```

### Depuis les sources

```bash
git clone https://github.com/fabrice/autogit.git
cd autogit
pip install .
```

### Avec l'intégration Claude API (optionnel)

```bash
pip install autogit[ai]
export ANTHROPIC_API_KEY=sk-ant-...
```

Sans cette extra, `autogit` fonctionne parfaitement — seules les commandes `ai-*` sont désactivées (avec un message d'aide clair si on les appelle).

## Démarrage rapide

```bash
# État du dépôt
autogit status

# Commit + push en une commande
autogit sync -m "feat: add new feature"

# Mode cron (commit + push non-interactif, message auto-généré)
autogit --auto

# Menu interactif (sans sous-commande)
autogit
```

## Commandes

### Opérations Git

| Commande | Description |
|----------|-------------|
| `status` | État du dépôt (branche, fichiers modifiés, dernier commit) |
| `branches` | Lister les branches |
| `branch <name> [--create]` | Créer/changer de branche |
| `check` | Vérifier l'état Git (HEAD détaché, merge/rebase/cherry-pick, conflits) |
| `untracked` | Lister les fichiers non suivis (`??`) — **aucune suppression locale** |
| `exclude [files...]` | Exclure des fichiers du repo distant (`git rm --cached` + `.gitignore`) — **fichiers conservés en local** |
| `backup` | Sauvegarder les fichiers suivis vers un dossier daté |
| `history [-n N]` | Historique des commits |

### Commit et push

| Commande | Description |
|----------|-------------|
| `commit -m "msg"` | Commit |
| `push` | Push vers le remote |
| `sync -m "msg"` | Commit + push (séquence canonique) |
| `session-logs` | Logs de session CLI |

### Modes globaux

| Flag | Description |
|------|-------------|
| `--auto` | Mode non-interactif : commit + push avec message auto-généré (`patch YYYYMMDD_HHMMSS`) |
| `--auto-message "msg"` | Message personnalisé en mode `--auto` |
| `--json` | Sortie JSON brute (pour scripts et intégrations) |
| `--cwd <path>` | Spécifier le dépôt Git cible (défaut : répertoire courant) |
| `--timeout N` | Timeout en secondes pour les opérations git |
| `--version` | Version de `autogit` |

### Intégration Claude API (optionnel)

| Commande | Description |
|----------|-------------|
| `ai-commit` | Génère un message de commit conventionnel via Claude (analyse le diff) |
| `ai-resolve <file>` | Propose une résolution pour un fichier en conflit git |
| `ai-summary [-n N]` | Résume les N derniers commits en prose naturelle |
| `ai-status` | Affiche le statut de l'intégration Claude (SDK + clé API) |

## Sécurité — la doctrine en détail

### Ce que `autogit` ne fait JAMAIS

- ❌ `git clean -fd` — supprime les fichiers non suivis du disque
- ❌ `git rm <file>` (sans `--cached`) — supprime du disque
- ❌ `os.unlink()`, `os.remove()`, `shutil.rmtree()`, `pathlib.Path.unlink()` — suppression Python directe
- ❌ Aucune opération destructive sans confirmation explicite

### Ce que `autogit` fait à la place

- ✅ `exclude` : `git rm --cached <file>` (désindexe sans toucher au disque) + ajout au `.gitignore` + commit + push
- ✅ `untracked` : liste les fichiers non suivis, propose `git add` ou `exclude` (jamais de suppression)
- ✅ `check` : vérifie l'état Git avant commit/push (refuse si merge/rebase/cherry-pick/conflits en cours)

### Validation au niveau du code

La politique de sécurité est enforced dans `autogit/security.py` :

```python
from autogit.security import assert_no_local_deletion

# Avant chaque appel git, la commande est validée
assert_no_local_deletion(["clean", "-fd"])  # lève SecurityError
assert_no_local_deletion(["rm", "file.txt"])  # lève SecurityError
assert_no_local_deletion(["rm", "--cached", "file.txt"])  # OK (désindexe seulement)
```

Cette validation est appelée par `git_ops.run_git()` avant chaque exécution subprocess. Il est impossible de contourner la politique sans modifier le code source.

## Exemples

### Exclure un fichier secret du repo (sans le supprimer localement)

```bash
# Le fichier secret.env existe sur le disque et est suivi par Git
$ autogit exclude secret.env --force

# Résultat :
# - git rm --cached secret.env (désindexé du repo)
# - secret.env ajouté au .gitignore
# - commit + push
# - secret.env EST TOUJOURS sur le disque local
```

### Mode cron (sauvegarde automatique)

```bash
# Crontab : toutes les heures en semaine
0 * * * 1-5 /usr/local/bin/autogit --auto --auto-message "auto-save $(date +\%H:\%M)"
```

### Intégration Claude API

```bash
# Générer un message de commit depuis le diff
$ autogit ai-commit
Analyse du diff (1247 caractères) par Claude...
Message proposé : feat(security): add assert_no_local_deletion guard

Utiliser ce message ? (y/n/e=editer) : y
Commit créé : a1b2c3d

# Pousser en une commande
$ autogit ai-commit --yes --push
```

### Sortie JSON pour scripts

```bash
$ autogit --json status
{
  "current_branch": "main",
  "has_changes": true,
  "status": "M README.md\n?? new_feature.py",
  "last_commit": "a1b2c3d feat: add new feature"
}
```

## Structure du package

```
autogit/
├── __init__.py            # Métadonnées package (__version__)
├── __main__.py            # Entry point python -m autogit
├── cli.py                 # Parser argparse + menu interactif + mode auto
├── git_ops.py             # Opérations git via subprocess (12 fonctions)
├── security.py            # Politique sécurité (SecurityError, assert_no_local_deletion)
├── formatters.py          # 10 formatters NL + dispatcher JSON/NL
├── colors.py              # Color class cross-platform (ANSI + Windows VT)
├── session_log.py         # Logs de session (~/.autogit/logs/)
└── claude_integration.py  # Intégration Claude API optionnelle (lazy import)
```

## Configuration

### Variables d'environnement

| Variable | Défaut | Rôle |
|----------|--------|------|
| `ANTHROPIC_API_KEY` | (none) | Clé API Claude pour les commandes `ai-*` |
| `AUTOGIT_LOG_DIR` | `~/.autogit/logs/` | Dossier des logs de session CLI |

### Fichiers générés

- `~/.autogit/logs/session_YYYYMMDD_HHMMSS.log` — un fichier de log par session CLI
- `.gitignore` (à la racine du dépôt cible) — mis à jour par `exclude`
- `.autogit_backups/session_YYYYMMDD_HHMMSS/` — créé par `backup` (à la racine du dépôt cible)

## Compatibilité

- **Python** : 3.8, 3.9, 3.10, 3.11, 3.12
- **OS** : Windows 10+, Linux, macOS
- **Git** : 2.20+ (toute version supportant `git rm --cached`, `git status --porcelain`)
- **Dépendances** : aucune (stdlib uniquement). `anthropic` est optionnel (`pip install autogit[ai]`).

## Roadmap

- [x] v0.1.0 — Extraction standalone (Phases 1-3)
  - [x] Package Python pur, zéro dépendance externe
  - [x] 14 commandes Git (status, branches, commit, push, sync, exclude, backup, ...)
  - [x] Mode `--auto` cron-friendly
  - [x] Menu interactif
  - [x] Intégration Claude API (`ai-commit`, `ai-resolve`, `ai-summary`, `ai-status`)
- [x] v0.2.0 — API HTTP pour pilotage LLM distant
  - [x] Serveur HTTP stdlib (`autogit-server`), zéro dépendance externe
  - [x] 6 endpoints REST (`/health`, `/status`, `/history`, `/commit`, `/push`, `/sync`)
  - [x] Authentification Bearer token (comparaison temps constant)
  - [x] Sécurité héritée : toutes les routes passent par `assert_no_local_deletion()`
- [ ] v0.3.0 — Tests unitaires et CI
  - [ ] Suite pytest complète (cible : 90% de couverture)
  - [ ] GitHub Actions (lint, test, build wheel sur Windows/Linux/macOS)
- [ ] v0.4.0 — Fonctionnalités avancées
  - [ ] `branch --create` enrichi (gestion de branches avancée)
  - [ ] `ai-resolve --apply-all` (résoudre tous les conflits en une commande)
  - [ ] `--ai-commit` intégré au mode `--auto` (commit intelligent cron)
  - [ ] Support des hooks git pre-commit
- [ ] v1.0.0 — Publication PyPI

## Origine du projet

`autogit` est extrait d'[Electra](https://github.com/assistantia-info), un système agentique LLM-agnostique auto-évolutif. La version Electra dépendait d'un service HTTP AutoGit (port 8002) ; la version standalone a été réécrite pour utiliser `subprocess` directement, supprimant toute dépendance réseau. La politique de sécurité absolue (jamais de suppression locale) est issue d'un incident réel survenu pendant le développement d'Electra, où `git clean -fd` a supprimé par deux fois un fichier non suivi critique.

## Licence

[MIT](LICENSE) — © 2026 Fabrice

## Contribution

Les contributions sont les bienvenues. Avant toute PR :

1. Vérifiez que `python -m py_compile autogit/*.py` passe
2. Respectez la doctrine de sécurité : aucune fonction nouvelle ne doit supprimer de fichiers locaux
3. Ajoutez des tests pour toute nouvelle fonctionnalité
4. Suivez le format des messages de commit conventionnels (`feat:`, `fix:`, `docs:`, etc.)

### Gardes-fous pour les contributeurs

Toute PR introduisant une des opérations suivantes sera rejetée :
- `git clean` (sans exception)
- `git rm` sans `--cached`
- `os.unlink`, `os.remove`, `shutil.rmtree`, `pathlib.Path.unlink`
- Toute fonction qui contourne `assert_no_local_deletion`

La sécurité absolue est l'identité du projet. Pas de compromis.

---

## English summary

**autogit** is a Python CLI for Git where deleting local files is technically impossible — the guard is enforced in code, not documentation.

**Why it exists:** during development of [Electra](https://github.com/assistantia-info), `git clean -fd` wiped a critical file twice. The fix became a standalone tool.

**Key features:**
- `autogit sync -m "msg"` — commit + push in one command
- `autogit exclude file` — remove from repo without touching disk
- `autogit --auto` — cron-friendly non-interactive mode
- Optional Claude API integration (`ai-commit`, `ai-resolve`, `ai-summary`)
- Optional HTTP API for remote LLM control (`autogit-server`)
- Zero dependencies (stdlib only). Provider-agnostic: GitHub, GitLab, Gitea, any git server.

```bash
pip install autogit
autogit sync -m "feat: my first commit"
```

Built with [Electra](https://github.com/assistantia-info) — a self-evolving AI system. By a non-coder. Zero lines written manually.