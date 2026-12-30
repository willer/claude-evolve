# claude-evolve (Claude Code plugin)

Evolutionary algorithm search, driven from inside Claude Code. Install it from
the marketplace and it runs standalone — **no npm package, no pip install, no
external model CLIs.** The `evolution.csv` engine and sandboxed evaluator are
self-contained in this plugin (`lib/`, stdlib-only), and the AI steps run as
Anthropic subagents.

## What it does

Evolution is a greenhouse: each generation grows new algorithm variants from the
best of the last one. The loop is always the same:

1. **Ideate** new variants from the top performers + your `BRIEF.md` (dice roll: Opus 5.6, Fable 5.2, GPT-6.3 Astra, Gemini 4 Neon, Grok 4.7).
2. **Code** each variant by editing a copy of its parent algorithm (codex-first, Opus judge/fallback).
3. **Score** each variant by running your `evaluator.py` under a sandbox (Haiku /
   deterministic).
4. Record the result in `evolution.csv` and repeat.

You provide `BRIEF.md`, a starting `algorithm.py`, and an `evaluator.py`; the
plugin runs the loop.

## Skills

| Skill | Tier | Does |
|-------|------|------|
| `evolve` | orchestrator | Runs the whole loop as a self-respawning pool of background worker subagents. The main conversation stays a clean dashboard. Equivalent to `claude-evolve run`. |
| `evolve-ideate` | Opus + Fable (high) + external models | One generation of ideation. Seven parallel branches (3 framed novel / hill-climb / clean start / structural / crossover); each rolls its source on a d8 — 2/8 Opus and 2/8 Fable via one pinned `ideator`/`ideator-fable` subagent, 2/8 codex GPT-6.3 Astra, 1/8 Gemini 4 Neon (`agy`), 1/8 Grok 4.7, the external three run directly by `scripts/ideate_branch.py` with no subagent. Appends new `pending` rows. Run one at a time per workspace. |
| `evolve-code` | Opus (medium) | Write the code for one candidate: resolve parent, copy to `evolution_<id>.py`, implement its description. |
| `evolve-score` | Haiku | Score one candidate: syntax-check, optional `validator.py`, sandboxed `evaluator.py`, write the number to the CSV. Deterministic — the subagent only exists to keep evaluator noise out of the main thread. |

## Workspace

A workspace is any directory with a `config.yaml` (and the `algorithm.py` /
`evaluator.py` / `BRIEF.md` it points at). Skills take `--working-dir DIR`; with
no flag they auto-detect `evolution/config.yaml` or `./config.yaml`. The
`templates/` directory in the repo root has starter files.

## Design notes

- **Self-contained & stdlib-only.** The deterministic engine (CSV file-locking,
  ID generation, sandboxed evaluation) lives under `lib/` and needs nothing
  installed — no npm, no `pip` — falling back to a minimal config parser when
  PyYAML is absent. This plugin is the home of that engine, not a copy of it.
- **Fixed model roles, defined in `agents/` and `scripts/`.** Opus and Fable at high effort ideate
  (`agents/ideator.md`, `agents/ideator-fable.md`), sharing the slots with external models the ideation dice
  roll picks (`scripts/ideate_branch.py` owns those model IDs and runs them
  without a subagent wrapper); codex (GPT-5.6 Luna) codes first with the Opus worker
  (`agents/coder.md`, medium effort, restricted tools) judging and falling back to
  coding itself; the evaluator scores. Each agent definition pins its model/effort and
  carries the role's protocol as a system prompt — which also keeps the
  security rules above the untrusted CSV descriptions the workers read.
  (Earlier claude-evolve experiments with a multi-model bandit, escalation
  tiers, and an Ollama-embedding novelty filter are intentionally left out for
  simplicity.) Novelty is enforced by handing the ideators the existing
  descriptions and telling them to stay distinct.
- **Coder findings.** A coder that learns something the CSV does not show (the
  change was inert, the evaluator crashed for a named cause, the idea could not be
  built as described) appends one sentence to the workspace's `findings.jsonl` with
  `evolve_csv.py add-finding`. The script takes the scores from the CSV, and the
  newest 100 findings go into every ideation prompt. This is the only channel
  between agents besides `evolution.csv`: ideation branches stay isolated from each
  other.
- **Two views of the board.** Most branches see the whole history: every past idea,
  the notes and the findings, up to a limit per model (`DESC_BUDGET` and `NOTES_BUDGET` in
  `scripts/ideate_branch.py`). Each past idea is one line, its ID, score and a Haiku
  summary (`scripts/summarize_ideas.py`, kept in `idea-summaries.jsonl`), and an ideator can open the
  full text by ID. When a board is over the limit, the lines are shortened before the oldest are
  dropped. Results for the held-out years (config `holdout`, default 2026 and every later year) are never shown: ideators
  read a cleaned copy of the board under `/tmp/evolve-read`.
  The clean-start branch sees only the leader's code, the BRIEF and a
  target score, and its ideas are tagged `+clean` in `idea-LLM`, for example `opus-5.6+clean`.
  `clean_start` under `ideation_strategies` sets how many per generation, taken from
  `hill_climbing`. The default is 0 (off); the config template for new workspaces sets 2.
- **`scripts/`** are thin JSON-emitting CLIs the skills call:
  `evolve_csv.py` (all CSV reads/writes + ideation context), `ideate_branch.py`
  (assembles one ideation branch's prompt from the context; runs the external
  CLI for non-Opus sources), `prepare.py` (parent resolution + file copy),
  `score.py` (sandboxed evaluation). All AI judgment
  lives in the skills/subagents; everything deterministic lives in the scripts.

## Honesty

A failing candidate is a real result — it gets recorded (`failed`,
`failed-validation`, `failed-parent-missing`) and the loop moves on. The plugin
never fakes a score, weakens the evaluator, or edits a candidate just to make it
pass. If the evaluator itself is broken, the run stops and says so.
