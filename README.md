# claude-agents-harness

Template pour travailler avec **plusieurs agents Claude Code en parallèle**, tous branchés sur
un **harness commun** versionné dans le repo, avec un **reviewer automatique** sur chaque Pull Request GitHub.

Pensé pour tourner sur un abonnement **Claude Pro** sans exploser le quota.

```
Toi ──► agents-up.sh ──► worktree A (agent/feature-a) ─┐
                    └──► worktree B (agent/feature-b) ─┼─► /ship ─► PR GitHub
                                                       │              │
              CLAUDE.md + .claude/ (règles communes) ──┘              ▼
                                                    CI (ruff + pytest) + Claude PR Review
                                                                      │
                                                     @claude pour corriger ◄──┘
```

## 🛰️ Flotte de recherche autonome (SHAD)

Une flotte d'agents Claude qui mène **seule** des expériences de détection d'anomalies sur
[SHAD](https://github.com/scality/shad) (télémétrie réelle de clusters Scality RING,
171 dimensions, pannes disque / serveur / nœud de stockage), puis fait **vérifier** ses
résultats par un contrôle indépendant avant de proposer une PR. Aucune conversation à ouvrir :
tu poses un label sur une issue, et tout tourne dans GitHub Actions sur ton abonnement Pro.

```mermaid
flowchart LR
    I["Issue + label experiment"] --> P["Planificateur<br/>(Claude)"]
    I --> D["Données SHAD<br/>train / dev / holdout"]
    P -->|plan validé par du code| E1["Expérimentateur 1<br/>(Claude)"]
    P --> E2["Expérimentateur 2<br/>(Claude)"]
    P --> E3["Expérimentateur 3<br/>(Claude)"]
    D -->|train + dev seulement| E1 & E2 & E3
    E1 & E2 & E3 --> V["Vérificateur<br/>(code, pas de LLM)<br/>holdout × 3 graines"]
    D -->|holdout| V
    V --> A["Auditeur<br/>(Claude, lecture seule)"]
    A --> R["PR : résultats + leaderboard"]
    R --> H["Toi : tu merges ou pas"]
```

**Lancer une campagne**
```bash
gh label create experiment --color 0e8a16 --description "Lance la flotte de recherche"
gh issue create --title "Mieux détecter les pannes disque" \
  --body "Le leaderboard montre que ... Essaie des approches qui exploitent les corrélations entre métriques d'un même serveur." \
  --label experiment
```
Ou à la main : *Actions → Research fleet → Run workflow*. Le planificateur commente l'issue avec
son plan, les expérimentateurs travaillent en parallèle, et la flotte répond sur l'issue avec le
lien de la PR et le tableau des verdicts.

**Les garde-fous** (ce qui fait la différence entre « des agents » et « des résultats fiables ») :

| Risque | Garde-fou |
|---|---|
| Plan farfelu ou dangereux | `fleet plan-validate` : 1 à 3 expériences, ids contrôlés, avant de lancer quoi que ce soit |
| Sur-optimisation sur le test | Les expérimentateurs ne reçoivent **jamais** le split holdout (artefact séparé, vérifié par un `test ! -e`) |
| Code qui triche (lit des fichiers, réseau, commandes) | Audit statique AST : liste blanche d'imports, `open`/`eval`/`np.load` interdits ; outils de l'agent limités à `python -m fleet run` et `check` |
| Résultat annoncé faux ou non reproductible | Le vérificateur relance le code (même hash SHA-256) et doit retrouver le score dev au millième |
| Chance ou instabilité | Score holdout moyenné sur 3 graines, alerte si écart-type > 0,05 |
| Score trop beau | Alerte si chute dev → holdout > 0,15 ou si VUS-PR > 0,98 (fuite probable) |
| Ce qu'un contrôle automatique ne voit pas | Agent auditeur en lecture seule, qui n'a pas écrit le code |
| Décision finale | Une PR : le leaderboard ne change qu'au merge, par un humain |

**Résultats actuels** : [research/LEADERBOARD.md](research/LEADERBOARD.md). Chaque run laisse
un journal dans `research/runs/`, les notes de chaque agent (échecs compris) dans
`research/notes/`, et des résultats signés par le hash du code dans `research/results/`.

**Localement**
```bash
pip install -e ".[dev,fleet]" && pip install --no-deps "TSB-AD==1.5"
git clone --depth 1 https://github.com/scality/shad ../shad
python -m fleet prepare --shad-root ../shad          # data/{train,dev,holdout}.npz
python -m fleet run kmeans_ad                         # ce que fait un expérimentateur
python -m fleet verify kmeans_ad --claims fleet_out/claims   # ce que fait le vérificateur
```

**Quota Pro** : Sonnet partout, `--max-turns` borné (10 / 30 / 12), 2 expérimentateurs en
parallèle maximum. Une campagne de 3 expériences consomme une bonne part d'une fenêtre de 5 h :
lance-la quand tu ne t'en sers pas.

## Contenu

| Élément | Rôle |
|---|---|
| `CLAUDE.md` | Règles communes lues par tous les agents (stack, workflow git, économie de quota) |
| `.claude/agents/reviewer.md` | Sous-agent **reviewer** (Sonnet, lecture seule) : bugs, sécurité, fuite de données, tests |
| `.claude/agents/tester.md` | Écrit et lance les tests manquants |
| `.claude/agents/data-scientist.md` | EDA, baselines, pipelines sklearn, évaluation honnête |
| `.claude/agents/doc-writer.md` | README / docstrings / changelog (Haiku, le moins cher) |
| `.claude/commands/` | Commandes `/review`, `/ship`, `/task <issue>` |
| `.claude/hooks/` | Formatage auto (ruff) après chaque édition + blocage si lint/tests cassés |
| `.claude/settings.json` | Permissions : autorise tests/lint/git local, demande avant push, interdit `.env` et `push --force` |
| `.github/workflows/claude-review.yml` | Review automatique de chaque PR par Claude |
| `.github/workflows/claude.yml` | `@claude` dans une issue ou une PR → il fait la tâche |
| `.github/workflows/ci.yml` | CI classique (gratuite) : ruff + pytest |
| `scripts/agents-up.sh` | Lance N agents en parallèle (1 worktree + 1 branche + 1 fenêtre tmux chacun) |
| `scripts/install-harness.sh` | Copie le harness dans un autre de tes repos |
| `.github/workflows/research-fleet.yml` | Flotte de recherche : planificateur → expérimentateurs en parallèle → vérificateur → auditeur → PR |
| `.github/fleet-prompts/` | Consignes des agents de la flotte (planificateur, expérimentateur, auditeur) |
| `src/fleet/` | Partie déterministe de la flotte : données SHAD, métriques, audit statique, vérificateur, leaderboard |
| `research/` | Détecteurs, résultats vérifiés, notes des agents, journal des runs, leaderboard |

## Installation (une fois)

```bash
# 1. Claude Code (connecte-toi avec ton compte Pro quand il le demande)
npm install -g @anthropic-ai/claude-code
claude

# 2. Outils
pip install -e ".[dev]"
sudo apt install tmux gh   # ou brew install tmux gh
gh auth login

# 3. Token pour GitHub Actions (utilise ton abonnement, pas de facturation API)
claude setup-token
gh secret set CLAUDE_CODE_OAUTH_TOKEN   # colle le token
gh label create claude-review --color 7057ff --description "Relancer la review Claude"
```

> ⚠️ Ne définis **pas** `ANTHROPIC_API_KEY` dans ton environnement : sinon Claude Code facture à l'usage via l'API au lieu d'utiliser ton abonnement.

## Installation sous Windows

Dans PowerShell (sans droits admin) :
```powershell
winget install Git.Git GitHub.cli          # Git Bash + gh
irm https://claude.ai/install.ps1 | iex    # Claude Code
# rouvre un terminal, puis :
gh auth login
claude                                     # connexion avec le compte Pro
claude setup-token                         # copie le token affiché
gh secret set CLAUDE_CODE_OAUTH_TOKEN      # colle-le
pip install -e ".[dev]"
```
Le mode duo se lance avec `.\scripts\duo.ps1` au lieu de `scripts/duo.sh` : il ouvre deux onglets Windows Terminal au lieu de tmux.

## Mode duo : builder + reviewer (recommandé sur Pro)

```bash
python scripts/roadmap-to-issues.py --apply   # une fois : ROADMAP.md → issues GitHub
scripts/duo.sh                                # lance les 2 agents
tmux attach -t duo-claude-agents-harness
```

| Agent | Ce qu'il fait | Coût en quota |
|---|---|---|
| **builder** | `/next` : prend l'issue `builder` suivante, code, teste, ouvre la PR. Corrige avec `/fix-review` quand le reviewer demande des changements | Sonnet, seulement quand il travaille |
| **reviewer** | `reviewer-watch.sh` vérifie les PR toutes les 2 min avec `gh` (gratuit). Il réveille Claude seulement pour une PR pas encore relue, poste le rapport et pose `reviewed` / `changes-requested` | Nul tant qu'il n'y a pas de nouvelle PR |
| **toi** | Tu écris les issues, tu merges, tu tranches | — |

La feuille de route complète est dans [ROADMAP.md](ROADMAP.md).

## Utilisation au quotidien

**Une tâche, un agent :**
```bash
claude
> /task 12          # lit l'issue #12, crée la branche, propose un plan
> ...               # il implémente
> /review           # le sous-agent reviewer relit
> /ship             # tests → review → commit → PR
```

**Plusieurs agents en parallèle :**
```bash
scripts/agents-up.sh api-cleanup add-tests
tmux attach -t agents-claude-agents-harness     # Ctrl-b n / Ctrl-b p pour naviguer
scripts/agents-down.sh                           # nettoie ce qui est mergé
```

**Sur GitHub :**
- En mode duo, c'est l'agent reviewer local qui relit chaque PR.
- PC éteint ? Ajoute le label `claude-review` à la PR, et GitHub Actions fait la review à sa place.
- Écris `@claude corrige le point 🔴 du reviewer` en commentaire → il pousse le correctif.

## Pourquoi c'est optimisé pour un abonnement Pro

- **Bon modèle pour chaque rôle** : reviewer et tester sur Sonnet, docs sur Haiku. Opus seulement si tu le choisis pour la session principale.
- **Le reviewer ne consomme rien tant qu'il n'y a pas de nouvelle PR.** La surveillance passe par `gh`, et la review GitHub ne se lance que sur label.
- **Les hooks font le travail mécanique** (format, lint, tests) : ça ne consomme pas de quota.
- **`--max-turns`** borne chaque exécution dans GitHub Actions.
- **2 ou 3 agents en parallèle maximum sur Pro.** Le quota (sur 5 h et à la semaine) est partagé entre claude.ai, Claude Code et les Actions.

## Réutiliser sur un autre projet

```bash
scripts/install-harness.sh ../mon-projet-rag
```
Ensuite, adapte la section *Stack* de `CLAUDE.md`.
