# Plan

Completed and accepted work is in git history (`git log docs/PLAN.md`).
- [ ] compare clean-start ideas with the rest once about 300 `+clean` ideas are scored; see TRUTH (2026-12-27)
- [x] hold out every year from 2026 on, not only 2026, so 2027 results stay away from ideators too. Plugin 0.3.20. See TRUTH.
- [x] keep held-out (2026) results away from ideators: filtered context, and a cleaned copy of the board to read. Plugin 0.3.19. See TRUTH.
- [x] show ideators one line per existing idea (ID, parent, score, stats, Haiku line on what it changed) and let them open the full text by ID. Plugin 0.3.18. See TRUTH.
- [x] give Fable a smaller history budget than Opus: Claude Code compacts it at about 350K tokens. Plugin 0.3.17. See TRUTH.
- [x] show ideators far more of the board (per-source history budgets) and add clean-start ideas (leader's code, BRIEF, target score only)
  - `DESC_BUDGET`, `NOTES_BUDGET`, `clean_start` strategy and `--prompt-only` in `ideate_branch.py`; `clean_start` and `clean_start_stretch` in `config.yaml`; evolve-ideate skill, ideator agents, READMEs. Plugin 0.3.16. See TRUTH.
- [x] even out the ideation roll for Opus 5.6 (d8: 2/8 Opus 5.6, 2/8 Fable 5.2, 2/8 Astra, 1/8 Neon, 1/8 Grok) and tag ideas with the model release
  - Pinned model IDs in `plugin/agents/ideator*.md`, `IDEA_TAGS` in `ideate_branch.py`, `append-ideas` rejects untagged ideas. Plugin 0.3.14. See TRUTH.
- [x] add Gemini 4 Neon (xhigh, via `agy`) to the ideation roll in Argon's 1/8 slot (agy dropped Argon)
  - `neon` source in `ideate_branch.py`, evolve-ideate roll and re-roll text, evolve skill, both READMEs, both manifests. Plugin 0.3.12. See TRUTH.
- [x] reweight ideation toward Fable 5.2: d8 roll, 1/8 Opus 5.5, 3/8 Fable 5.2, 2/8 Astra, 1/8 Argon, 1/8 Grok
  - evolve-ideate roll + re-roll example, `ideate_branch.py` policy note, both READMEs. See TRUTH.
- [x] add Fable 5.1 high back to the ideation roll for idea diversity: 2/6 Opus 5.5 high, 1/6 Fable 5.1 high, 2/6 Astra xhigh, 1/6 Grok 4.7
  - New `plugin/agents/ideator-fable.md`; `fable` source in `ideate_branch.py`; evolve-ideate roll and dispatch; READMEs, manifests. Plugin 0.3.7. See TRUTH.
- [x] switch ideation from Fable 5.1 xhigh to Opus 5.5 high (benchmarks + newer knowledge); keep Astra, skip Sol
  - `plugin/agents/ideator.md` → opus/high; dice-roll source `fable` → `opus` in `ideate_branch.py`, both skills, both READMEs, both manifests. Plugin 0.3.3. See TRUTH.
- [x] make sure that greenhouse launches its shells niced, so the evolutions run niced. the inference should NOT run niced though.
  - Evolution, adhoc, shell and backtest-all sessions now start under `nice -n 10`; only the inference-all tool session runs at normal priority (`greenhouse/src/core/state.ts`).
  - Running sessions keep their old priority until restarted, and inference-all run by hand from a niced Greenhouse shell stays niced, because a process can't lower its niceness without root.
  - If it misbehaves, check `ps -o nice= -p <pid>` on the claude process and on inference-all's children. The app needs `./run-greenhouse` to pick up the change.