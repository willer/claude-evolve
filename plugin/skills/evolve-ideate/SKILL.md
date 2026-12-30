---
name: evolve-ideate
description: Run one generation of ideation for a claude-evolve workspace. Reads the top performers, BRIEF, and accumulated notes, then runs parallel ideation branches — three isolated framed branches for novel exploration plus one each for hill climbing, structural mutation, and crossover, and a clean-start branch that sees only the leader's code, the BRIEF and a target score. Each branch rolls its idea source — Opus 5.6 or Fable 5.2 (high, via one pinned ideator subagent) or an external model run directly by script (codex GPT-6.3 Astra, Gemini 4 Neon via Antigravity, or Grok 4.7) — then the best ideas are selected and appended as pending rows in evolution.csv. Use when the user says "ideate", "generate new ideas", "make the next generation", or when the omnibus evolve loop drains its pending queue. Run only ONE ideation at a time per workspace.
argument-hint: "[--working-dir DIR] [count]"
---

# evolve-ideate

Generate the next batch of candidate ideas for an evolution workspace. It fans out parallel branches — three isolated, differently-framed branches for novel exploration (best-of-pool selection afterward) plus one per remaining strategy — each proposing variants grounded in the current best performers and the BRIEF, then writes the winners to `evolution.csv` as `pending` rows for the coding/scoring loop to pick up.

Every branch's prompt is assembled by `scripts/ideate_branch.py` from the context JSON — never by hand, and never inlined into an `Agent` call. An `opus` or `fable` branch is ONE ideator subagent (`claude-evolve:ideator` or `claude-evolve:ideator-fable`) that reads the prompt file; an external branch (`codex`/`neon`/`grok`) is the script running that CLI itself, with no subagent at all. That is what keeps this skill cheap: the orchestrator never carries the BRIEF, notes, or thousands of descriptions in its own context, and no Claude turn is spent wrapping a codex call.

> **One at a time.** Two concurrent ideation runs would race on candidate IDs and generation numbering. This skill takes a lock and refuses to start if another ideation is in progress for the same workspace.

## Step 1 — Resolve plugin root, build context, take the lock

```bash
PLUGIN_ROOT="$CLAUDE_PLUGIN_ROOT"; echo "PLUGIN_ROOT=$PLUGIN_ROOT"
WS=<WORKING_DIR>
RUN=/tmp/evolve-ideate/$(basename "$WS")-$(date +%s); mkdir -p "$RUN"
python3 "$PLUGIN_ROOT/scripts/evolve_csv.py" --working-dir "$WS" context --n 5 > "$RUN/ctx.json"
python3 -c "
import json; d=json.load(open('$RUN/ctx.json'))
print({k:(v if k not in ('brief','notes','findings','existing_descriptions','top_performers','cross_evolution_wins') else '<%d>'%len(v)) for k,v in d.items()})
for p in d['top_performers'][:8]: print(' ', p['id'], p['basedOnId'], round(p['performance'],6), p['description'][:110].replace(chr(10),' '))"
```

Print the summary only — do NOT `cat` ctx.json; it can be megabytes. The summary gives you `generation`, `evolution_dir`, `total_ideas`, `strategies`, and `novel_intents` (name → `{count, rule}`).

Take the lock (auto-expires after 30 min in case a prior run crashed):

```bash
LK="<evolution_dir>/.evolve-ideate.lock"
[ -n "$(find "$LK" -maxdepth 0 -mmin +30 2>/dev/null)" ] && rm -rf "$LK"
if mkdir "$LK" 2>/dev/null; then echo "LOCK_ACQUIRED"; else echo "LOCK_HELD"; fi
```

If `LOCK_HELD`: tell the user ideation is already running for this workspace and stop. Otherwise continue. **Always `rm -rf "$LK"` before you finish**, including on error.

**Summaries.** Then write the missing one-line summaries of long descriptions (Haiku, under a cent for a normal generation). A board's first time writes them for its whole history, about 5 minutes and 40 cents for 1,700 ideas, so give this command a 10-minute timeout. The same run has Haiku point out held-out results left in the notes:

```bash
python3 "$PLUGIN_ROOT/scripts/summarize_ideas.py" --working-dir "$WS" --max 2500
```

It is optional: if it fails or some stay missing, go on. Those ideas show the start of their description instead. Put its `errors` in the report. Skip this command when the config has `idea_summaries: false`.

## Step 2 — Allocate IDs, split by strategy, roll sources and frames

If the user gave a `count`, use it; otherwise use `total_ideas`. Reserve the IDs:

```bash
python3 "$PLUGIN_ROOT/scripts/evolve_csv.py" --working-dir "$WS" next-ids <generation> <count>
```

Split them across the strategies by the `strategies` counts, in the order that object lists them (skip any with count 0; its `clean_start` slots are already taken out of `hill_climbing`). Each strategy gets a disjoint slice. If the caller (user or a loop session) reports a knob-tweak plateau, shift hill-climbing slots to structural/novel — that is a judgment call you are allowed to make; say so in the report.

**Intents.** If `novel_intents` is non-empty, split the novel slice by its counts in the order the intents appear: the first `count` IDs carry the first intent, the next slice the second, and so on; leftover novel IDs are FREE. Build the `--intents` JSON (`{"<id>":"<intent name>"}`) for the novel branches. The harness carries each intent's `rule` text into the prompt verbatim and never interprets it.

**Sources.** Five sources are rolled — `opus` (Opus 5.6, high), `fable` (Fable 5.2, high), `codex` (GPT-6.3 Astra, xhigh), `neon` (Gemini 4 Neon, xhigh, via Google's Antigravity CLI `agy`), and `grok` (Grok 4.7 at max, via a headless `claude -p` routed to OpenRouter, the diversity source: it attacks from a different direction). Roll once per branch on an 8-sided die — 2/8 `opus`, 2/8 `fable`, 2/8 `codex`, 1/8 `neon`, 1/8 `grok`. Model IDs, tags and the enabled set live in `scripts/ideate_branch.py` (`IDEA_TAGS`, `ENABLED_SOURCES`) and `agents/ideator*.md`, not here.

```bash
for s in novel_A novel_B novel_C hill_climbing clean_start structural_mutation crossover_hybrid; do
  r=$(( RANDOM % 8 ))
  case $r in 0|1) src=opus;; 2|3) src=fable;; 4|5) src=codex;; 6) src=neon;; *) src=grok;; esac
  echo "$s=$src"
done
```

**Frames.** Roll four distinct frames: the first three go to the novel branches, the fourth to structural_mutation. Hill climbing and crossover get none — they are convergent by design — and clean start gets none because it must see nothing but its code, the BRIEF and its target. The frame texts live in the script (`FRAMES`).

```bash
printf '%s\n' inversion biology remove_assumption crudest maximalist speedrunner transplant oncall | sort -R | head -4
```

## Step 3 — Launch the branches

For EVERY branch, run the script once. It writes `<out>.prompt.txt` and, for external sources, runs the CLI and writes the parsed ideas into `<out>`:

```bash
python3 "$PLUGIN_ROOT/scripts/ideate_branch.py" --working-dir "$WS" --context-file "$RUN/ctx.json" \
  --out "$RUN/<branch>.json" --source <src> --strategy <strategy> --ids <id1,id2,...> \
  [--frame <frame>] [--intents '<json>'] [--extra "<caller context: plateau facts, closed axes, constraints>"]
```

`--extra` is where the caller's situational context goes (e.g. "twelve candidates tie exactly at X — knob sweeps on axes A/B/C are inert; propose structural changes only"). Pass the same `--extra` to every branch except clean start.

**Clean start** (`--strategy clean_start`) takes no `--frame`, `--intents` or `--extra`, and the script refuses them. It works from the leader's code, the BRIEF and a target score, so it can break with the ideas the board has settled on. Tell it nothing else: a hint about past attempts defeats the comparison with the other branches. If the script says that there is no leader yet, or no code file for it, leave its slots empty and say so.

- **External branches (`codex`/`neon`/`grok`):** launch each script call with Bash `run_in_background: true`, all in one message. No `timeout` wrapper (the script has its own 30-min budget). You are notified when each exits. A branch that fails writes `"status":"error"|"timeout"` with the reason. **Re-roll it:** roll again with the same weights over the sources that have not failed this generation (a failed `grok` re-rolls 2/7 `opus`, 2/7 `fable`, 2/7 `codex`, 1/7 `neon`), and relaunch the branch with identical arguments on the new source. Repeat until it succeeds or every source has failed. A source that failed once is out for the rest of the generation, so later failures skip it. Tag the ideas with the source that produced them, and name every failure and its reason in the report.
- **Opus and Fable branches:** run the script in the FOREGROUND (it only writes the prompt and exits instantly), then launch one `Agent` per branch with `subagent_type: "claude-evolve:ideator"` for `opus` or `"claude-evolve:ideator-fable"` for `fable` (no `model` override — each agent pins its own). The Agent's prompt is the `agent_prompt` string the script printed (also in `<out>`), copied exactly, and nothing else. It names the prompt's part files: a long prompt is split because one Read cannot return it whole.

`novel_exploration` runs as **three branches** (novel_A/B/C). All three get the same full slate of novel IDs, the same intents, and the same `--extra`, but each gets its own frame and source, and none sees the others' output. That isolation is the point: branches that see each other collapse into one wider thought. You pool their ~3× ideas in Step 4. The other strategies run one branch each.

Every branch except clean start sees each existing idea as one line, `ID < parent | score stats | what it changed`, and can open the full text at `<room>/ideas/<ID>.txt`, where `room` is in the branch's `<out>` JSON. You can read it too when you check for duplicates in Step 4.

**Held-out results.** `room` is a cleaned copy of the board, and ideators are told to read that and not the board's own folder: no result for the held-out years (config `holdout`, default 2026 and every later year) is in it or in any prompt. Never put one in `--extra`, and never use one to choose between ideas. They judge finished candidates, nothing else.

Launch everything in parallel: the background script calls and the `Agent` calls all go in one message.

## Step 4 — Collect, select, dedup, append

External branches: read `"ideas"` from each `<out>` JSON. Opus and Fable branches: parse the subagent's returned JSON array.

**Select the novel winners.** You hold ~3× ideas for N novel slots. If intents are assigned, select **per intent group**: pool the branches' candidates for each intent's slots (and for FREE) and pick that group's best — never promote across groups. Within each pool drop near-duplicates, then keep the best by novelty (distance from existing descriptions and from each other) and fit (does it plausibly attack the BRIEF's metric); prefer a diverse set over N variations of one angle. **Enforce intents honestly:** disqualify any intent-slot candidate that violates its rule, however promising — the quota exists because such ideas outcompete everything else at selection. If a pool has no compliant candidate, leave those slots unfilled and say so; never backfill from another group. Verify each winner's description starts with its `[<INTENT NAME>] ` tag (add it if the branch forgot; FREE ideas carry no tag). Reassign the reserved novel IDs to the winners in order, keeping each winner on a slot of its own intent. Remember which branch each winner came from.

Then drop any idea (all strategies) whose constants were chosen, or whose evidence is, a replay of the evaluator's scored windows/folds ("an exact replay scores X"). That is fitting the test set. The same goes for `--extra`: never run such replays to hand branches "evidence". Also drop any idea whose description is a near-duplicate of an existing description or of another new idea. Clean-start ideas get the same checks; they are the ones most likely to repeat an old idea, so count how many you drop. Keep the reserved IDs; don't invent new ones.

Tag each survivor's `idea-LLM` with the `idea_llm` value from its branch's `<out>` JSON (for example `opus-5.6`, or `opus-5.6+clean` from the clean-start branch), copied exactly; every branch's JSON has it, Opus and Fable included, and `append-ideas` rejects an untagged idea — non-novel IDs are disjoint per strategy so map by ID slice; novel winners by the branch that produced them.

Append the survivors in one call:

```bash
python3 "$PLUGIN_ROOT/scripts/evolve_csv.py" --working-dir "$WS" \
  append-ideas '[{"id":"gen03-001","basedOnId":"","description":"...","idea-LLM":"opus-5.6"},{"id":"gen03-002","basedOnId":"gen02-004","description":"...","idea-LLM":"astra-6.3"},...]'
```

It prints `{"added": N}`.

## Step 5 — Release + report

`rm -rf "$LK"`, then report one line: `Ideated generation <N>: added <added>/<count> ideas (<dropped> dropped as duplicates, <n> of them clean-start; <failed branch/source → re-rolled source>, if any)`. Don't paste the idea list unless asked — it's in the CSV.

## Honesty

- A failed branch is re-rolled (Step 3), never silently dropped. Only when every source has failed for a branch do you append what the others produced and leave its slots empty, saying which sources failed and why. Don't pad with filler to hit the count.
- If the caller asked for an explicit "converged / nothing non-inert left" verdict and the branches genuinely produced nothing that clears the bar, append nothing and say exactly that.
- If the BRIEF is empty or there are no completed performers yet, novel_exploration can still run, but say the context was thin.
