# TRUTH — what is known true about this repo

Running record of how things actually work, decisions and the reason for them, and findings
that outlive one pass. Checklist items live in `docs/PLAN.md`; long write-ups get their own
file under `docs/` and are linked from here.

## Greenhouse ↔ inference-all: production signals and pins

`~/GitHub/trading-strategies/inference-all` is the production launcher and the ONLY place
that says what actually trades. Greenhouse reads it (from the parent dir of each workspace,
mtime-cached) purely to annotate the R&D leader — it never changes what R&D resolves.

Each live signal is a python tuple `("<dir>", "<sym>", "<tf>", [flags…])`, and there are
**two** shapes:

- **solo** — `("ev-1d-soxl", …, ["--pin=gen823-001"])`. One workspace, one webhook.
- **MIXED / blend** — `("ev-1d-tqqq-high+ev-1d-htqqq", …, ["--signal-name=TQQQ-MIX",
  "--pin=ev-1d-htqqq:gen78-001", "--pin=ev-1d-tqqq-high:gen246-011"])`. The dir field is a
  `+`-joined list of workspaces whose raw signals inference.py **averages into one webhook**,
  and each leg carries its OWN pin, qualified by workspace name. A blend entry also spans
  several physical lines.

Greenhouse's original parser assumed the solo shape only and was line-based, so on a blend it
(a) never matched either workspace (the dir key was the literal `"a+b"` string), (b) missed the
pins entirely (they sit on continuation lines with no dir match), and (c) mis-captured
`ev-1d-htqqq:gen78-001` as the algo id `ev-1d-htqqq` because `:` fell outside its character
class. Net effect: the two TQQQ-MIX workspaces showed NO production pin at all — exactly the
case where the dashboard leader diverges most from what trades.

Now: `core/inferenceAll.ts` (pure, unit-tested) parses the file into
`Map<workspace, ProductionSignal{signalName, members, pin}>` — brace-balanced so multi-line
tuples are read whole, quote-aware comment stripping so a `--pin=` quoted in a comment cannot
poison a live entry, `#`-commented signals ignored (not live ⇒ not pinned), qualified pins
bound to their named member and an unqualified pin applied to every member. `productionTags()`
turns that plus the on-screen leader id into the detail-view pills. `WorkspaceRow.productionPin:
string | null` was REPLACED by `production: ProductionSignal | null` (no compatibility shim —
the old field could not express blend membership).

Blend membership is shown as its own magenta pill BEFORE the pin verdict, because it changes
what "deployed" means: the workspace drives only part of the live position, so a green
"deployed" there reads "deployed — TQQQ-MIX leg", not "this is the signal".

Verified 2026-08-04 against the real `inference-all`: 12 live tuples → 13 workspaces, every
pin resolved (including both TQQQ-MIX legs, `ev-1d-htqqq` → gen78-001 and `ev-1d-tqqq-high` →
gen246-011), and visually against a synthetic root through the `EG_SHOT` harness.

**Lockstep contract:** the tuple/flag grammar is owned by trading-strategies. If inference-all
grows a new pin or blend syntax, `core/inferenceAll.ts` must move with it or Greenhouse
silently reports a stale production picture.

## Greenhouse: the two per-generation charts share one X axis

The detail view stacks "Best score by generation" (sparkline) and "Year returns by
generation" (multi-line). Both read "by generation", so a reader compares them
left-to-right — but each can only plot the generations it has data for, and those sets
differ:

- a generation with no completed candidate has no score, so it is absent from the sparkline;
- a generation whose winner carries no `return_YYYY` has a score point but no year points.

Both charts used to position points by ARRAY INDEX, which stretched each chart's own subset
across the same pixel width. Gen 850 then sat at 40% of one panel and 92% of the other, and
on a board with year data only on recent generations the year lines were crushed against one
edge — which read as "the year data is missing" when it was only unreadable.

Now positions come from real generation numbers on ONE domain: `core/genAxis.ts` (pure,
unit-tested) computes `sharedGenDomain([sparkGens, yearGens])` = min of the two mins, max of
the two maxes, and `chartFracs` maps each chart's generations to 0..1 positions on it. The
renderer passes `ChartX = {fracs, ax}` to `sparklineSvg` / `multiLineSvg`; both call the same
`xAxisGen`, whose ticks come from `genTicks(ax, …)` — the DOMAIN, not the point list — so the
two enlarged views print identical "gen N" labels. A vertical line through the two panels is
the same generation.

`ChartX` is optional: the tiny fleet-list/grid sparklines pass none and keep index
positioning (no axis, no sibling chart to line up with).

Related: `GenStats.yearRow` (csv.ts) — the row that backs the year chart. Since
2026-11-15 it is the generation's `best` when that row carries `return_YYYY`, else null:
the year chart draws a generation only when it has a winner, the same rule as the score
chart. A generation of only pending/failed/skipped rows is not drawn even if some row has
year data. (Before, any row with year data could back the point, so winnerless
generations still showed up on the year chart.) The detail view's shared x axis always
starts at generation 0 (`sharedGenDomain([[0], sparkGens, yearGens])`), so the charts show
the full history even when only recent generations have points.

Verified 2026-08-06 through the `EG_SHOT` harness against a synthetic root built for the
mismatch (scores on gens 20–40, `return_YYYY` on gens 0–30): shared domain 0–40, the score
line starts at 50% of the panel, the year lines end at 75%, and the enlarged score chart
labels 0…40. 88/88 unit tests green, typecheck clean.

## Greenhouse: the leader summary panel is pure, and knows the ulcer index

The leader "algorithm summary" (detail view, peek popover) used to build its
metric list inside `renderer.ts` (`ratioMetrics` + `fmtMetric`/`fmtSpec`/`fmtNum`),
where nothing could test it. That logic is now `core/profile.ts` `leaderMetrics()`
— pure and unit-tested; the renderer keeps a one-line alias. Its contract is
unchanged: the workspace profile's columns first, in profile order and with the
profile's labels, then every remaining evaluator column raw, with `return_YYYY`
excluded (year returns have their own section).

`TRADING_METRICS` now carries the ulcer index, placed with the other pain
measures (Pain · **Ulcer** · CAGR/Pain · Alpha/Pain). Two spellings are accepted
because two exist upstream: `backtest.py`'s metrics dict key is `ulcer` (it
prints `Ulcer: {:.2f}`), while the evolved algorithms compute `ulcer_index`.
Whichever an evaluator writes into evolution.csv gets the same "Ulcer" label and
the same slot; a workspace with neither shows neither, so this is inert until an
evaluator emits it.

It is a RAW number, not a fraction — no percent formatting. As of 2026-08-07 NO
evolution.csv under `~/GitHub/trading-strategies` has an ulcer column yet (the
closest shipped pain columns are `pain_score`, `matspain`, `cagr_pain_ratio`,
`alpha_pain_ratio`, `alpha_matspain_ratio`), so this is forward-looking by
design — before the change an ulcer column would still have appeared, but
unlabelled and trailing after unrelated columns.

Verified 2026-08-07 through the `EG_SHOT` harness against a synthetic root whose
CSV carries `ulcer`: the harness now logs `leader-metrics=[…]` (the summary's
labels in render order) and printed
`["Sharpe","Sortino","CAGR","MaxDD","Win rate","PF","Trades","Alpha","Pain","Ulcer","CAGR/Pain","matspain"]`,
confirmed on the screenshot (`ULCER 7.11` between PAIN and CAGR/PAIN). 100/100
unit tests green, typecheck clean.

## Greenhouse: Winner / Pinned focus tabs in the detail view

When inference-all pins a workspace to an algo that is NOT the evolution
leader, the detail view used to show only the leader's summary, NAV chart, and
year returns, with a yellow "not deployed — prod pins <id>" pill as the sole
trace of what actually trades. Now a tab strip sits above the summary panel:
"★ Winner · <leader id>" (default) and "📌 Pinned · <pinned id>". Pinned swaps
the summary heading/description/metric grid, the walk-forward NAV chart
(`equity/<pinned id>.csv`), and the returns-by-year bars to the pinned row;
the `p` key toggles; the focus resets to Winner each time a workspace opens.
While Pinned is shown, the production pill reads green "deployed" — the algo on
screen IS what trades — and the pinned generation's row in the generation table
is cyan with a 📌.

What does NOT switch: the per-generation charts, the generation table, and the
Backtest panel are workspace-wide (backtest-all tests whichever champion it saw),
so they stay as they were. The tab strip is absent when the workspace is
unpinned, when the pin IS the leader (one view suffices), or when the pinned id
is not in the CSV.

The pinned row is resolved in `core/csv.ts`: `computeStats(text, pinId)` sets
`WorkspaceStats.pinned` (case-insensitive id match, null when it equals the
leader). The Poller reads the inference-all signal BEFORE stats and keys its
mtime cache on the pin too, so re-pinning in inference-all refreshes the tab
without a CSV change. Pure and unit-tested; the renderer only picks `focus`.

Verified 2026-08-29 through the `EG_SHOT` harness against a synthetic root
(leader gen03-001, `--pin=gen02-001`): `focus-tabs=["★ Winner · gen03-001","📌
Pinned · gen02-001"]`, then `focus-pinned head="Pinned — gen02-001 · 1.6000📌
production pin✓ deployed"`, then `focus-winner head="Leader — gen03-001 · 2.3000★
current winner⚠ not deployed — prod pins gen02-001"`; screenshot confirmed the
NAV chart and year bars changed with it. 95/95 unit tests green, typecheck clean.

## Greenhouse: launch-time self-update for the dev-tree .app

The DevRebuilder only catches source edits made while the app is RUNNING (it
watches src/ and repackages so the next Dock launch is fresh). Source changed
while the app was closed — an edit, a git pull — still launched the stale
bundle with no warning. Now `npm run build` (esbuild.mjs) writes
`dist/buildstamp.json` ({builtAt}), which ships inside the .app via the
`dist/**` packaging glob; at launch, main.ts compares the newest src/ mtime
(`DevRebuilder.newestSourceMtime`, same SOURCE_RE as the watcher, +2s slack)
against the running bundle's stamp. When stale it asks — "Update & Relaunch" /
"Not Now" — then repackages through the SAME single-flight guard as the watcher
(`DevRebuilder.packageOnce`), and on success quits and reopens the fresh .app
via a detached `sh -c 'sleep 1.5; exec open …'` (macOS `open` merely focuses a
running instance, so the reopen must happen after this process exits). A bundle
with no stamp predates the mechanism and counts as stale, so the first launch
after this change updates itself once.

Scope guards are unchanged from the watcher: packaged app inside its own dev
tree only (resolveDevSourceDir), disabled under EG_SHOT / EG_ROOTS /
EG_NO_AUTOREBUILD=1; shipped installs outside the source tree never see it.
A failed repackage shows an error dialog pointing at dev-rebuild.log and keeps
the current build running.

Verified 2026-08-29: buildstamp confirmed inside the packaged asar
(`npx asar extract-file … dist/buildstamp.json` → builtAt matching the
package), staleness compare exercised on live data on both sides (fresh build
→ not stale; src newer than stamp → stale). The dialog/relaunch path is
hands-on (WEBTESTS.md) — it needs a real Dock launch. 95/95 unit tests green,
typecheck clean.

## Plugin coder/judge runs on Opus medium, not Fable low (2026-09-07)

The `claude-evolve:coder` agent (`plugin/agents/coder.md`) is pinned to
`model: opus` / `effort: medium`. It was Fable at low effort, chosen for
efficiency. The reason for the switch is capacity, not quality: Fable carries
its own per-model session limit, separate from the global one, and the evolve
run's coder pool — which respawns continuously and is by far the highest-volume
Anthropic role in the loop — was exhausting the Fable limit well before the
global limit. Opus draws on the global budget instead, so the loop keeps
running longer.

Scope: the CODER/judge role only. Ideation is unchanged — `agents/ideator.md`
stays Fable 5.1 xhigh, and the ideation dice roll in
`scripts/ideate_branch.py` (`ENABLED_SOURCES` = fable/codex/grok, 3/6-2/6-1/6)
is untouched. Coding is still codex-first: codex (GPT-5.6 Luna) takes the first
pass and the Opus worker judges it, coding the candidate itself only when codex
falls short.

The model tag written to the CSV's `run-LLM` column when the worker codes a
candidate itself changed `fable` → `opus` (in both the agent and the standalone
`evolve-code` skill). `run-LLM` is free text — no enum, no migration needed —
so historical rows keep saying `fable` and that is correct: they were coded by
Fable. Greenhouse reads the column as an opaque string.

This is prompt/frontmatter configuration with no executable surface, so there
is no unit test for it; the check is that `plugin/agents/coder.md` frontmatter
parses with model/effort and that no coder-side `fable` reference survives
(`grep -rni fable plugin/` should return ideation-side hits only). Plugin
version bumped to 0.3.1.

## Enlarged charts carry a live hover readout (2026-09-09)

Clicking a chart used to give you a bigger repaint of the same static SVG: the
axis gutter named the min and the max and nothing else, so "what was the score
at generation 340" meant eyeballing a pixel against a tick. Every ENLARGED
chart now hit-tests the pointer and draws a crosshair, a dot per series, and a
tooltip with the exact values. Tile-sized charts are unchanged — hover is a
zoom-only affordance, so the fleet list stays cheap.

No chart library was added. The charts are hand-rolled SVG whose value→pixel
mapping only exists inside the chart function, so each function now BUILDS its
hover data while it lays its points out and parks it in a module-level
`pendingHoverCols`; the overlay calls `takeHoverCols()` immediately after the
render call that produced the markup it is inserting. Only the `axes` (enlarged)
path publishes, so a tile render can never clobber a pending set. Pulling in
Chart.js/uPlot would have meant re-deriving the three-pane NAV layout, the
shared generation domain, and the walk-forward badge in someone else's model —
far more work than a mousemove handler, for a chart that already draws right.

Hit-testing is x-only, against COLUMNS rather than points: the year-returns
chart has one line per `return_YYYY`, and a reader hovering a generation wants
that generation's whole cross-section, not whichever single line the cursor
happens to be nearest. It also means a pointer anywhere in the plot's height
finds a readout instead of having to trace a thin line.

The geometry is pure and unit-tested in `core/hover.ts` —
`nearestColumnIndex(xs, mx)` (binary search; a daily NAV curve is thousands of
columns and this runs on every mousemove) and `tipPlacement(...)` (above-right
by default, flipped at either edge, clamped as a last resort). The DOM side
lives in `renderer.ts` `attachChartHover(host, cols)`: crosshair and dots go in
a `<g class="hv-layer">` appended to the SVG and the tooltip in a sibling div,
so both die with the next `innerHTML` swap — there is no teardown to forget,
which matters because the interactive NAV viewer replaces its plot on every pan
and zoom.

Verified live via the EG_SHOT harness against `~/GitHub/trading-strategies`
(1d-fndf-inv): `zoom-hover={"tip":"gen 357best score0.8328","marks":2}`,
`year-hover={"tip":"gen 3692025+41.7%2026+34.0%","marks":3}`,
`nav-hover={"tip":"2020-07-09return+23.68%drawdown-5.53%position+100.0%","marks":4}`
— marks being 1 crosshair line plus one dot per series. A `tip:null` in those
lines is the regression signal that the enlarge went back to a static image.
102/102 tests green, typecheck clean.

## evolution.csv lock file: never unlink it

Both CSV engines (`plugin/lib/evolution_csv.py`, `lib/evolution_csv.py`) take
`flock()` on `<workspace>/.evolution.csv.lock` around every read-modify-write.
The release path used to `os.unlink` that file. That breaks the lock: the next
writer creates a NEW inode, so two processes can each hold an exclusive flock on
different inodes and both proceed. Observed 2026-08-14 in the ev-1d-fas
workspace: about nine rows scored by workers reverted to `status=running` with a
blank performance, because a concurrent writer rewrote the file from a stale
read. The fix is to leave the lock file in place forever (it is zero bytes and
gitignored territory); flock releases on close. `lib/csv-lock.sh`, the old bash
helper that also deleted "stale" locks after ten seconds, was dead code (nothing
sourced it) and is gone.

## README is plugin-first (2026-09-13)

The npm CLI is documented only as legacy. Install paths that are real today:
`claude plugin marketplace add willer/claude-evolve` + `claude plugin install
claude-evolve@claude-evolve`, and the same pair under `codex plugin marketplace
add` / `codex plugin add`. Codex is an install target but not a verified host
for the `/evolve` worker pool, which depends on Claude Code background
subagents; the README says so rather than claiming parity.

## Plugin ideation runs on Opus 5.5 high, not Fable 5.1 xhigh (2026-09-23)

Supersedes the ideation line in the 2026-09-07 coder entry above.
`plugin/agents/ideator.md` is `model: opus` / `effort: high`, and the dice-roll
source that launches it is renamed `fable` → `opus` in
`scripts/ideate_branch.py` (`SOURCES`, `ENABLED_SOURCES`) and the evolve-ideate
skill. The split is unchanged: 3/6 opus, 2/6 codex GPT-6 Astra xhigh, 1/6 Grok
4.6 max. Opus 5.5 was released 2026-09-22; the switch is based on its benchmarks
and its newer knowledge cutoff, not on evolution data. The trading-strategies
workspaces could not settle it: their rows almost never carry an `idea-LLM`
tag. Plugin-appended ideas are tagged `opus` from now on; old `fable` rows keep
their tag. GPT-5.6 Sol was not adopted for the codex slot: it is cheaper than
Astra, not better. Plugin 0.3.3.

## Failed ideation branches re-roll to another source (2026-09-25)

Supersedes the "no fallback to another model" rule from plugin 0.3.0. When an
external branch (`codex`/`grok`) returns `error`/`timeout`, the evolve-ideate
orchestrator re-rolls it with the normal weights over the sources that have not
failed this generation (a failed grok goes 3/5 opus, 2/5 codex) and relaunches
it with identical arguments. A failed source is out for the rest of that
generation. Ideas are tagged with the source that produced them; every failure
is still named in the report. The operator's reasoning: an empty slot costs a
whole generation's hill-climbing or crossover on the current leader, which is
worse than getting those ideas from a different model. `ideate_branch.py`
itself still never switches models; the re-roll is orchestrator logic in the
skill. Plugin 0.3.4.

Trigger: from 2026-09-17 every Grok branch failed with opencode's
`UnknownError` / "Unexpected server error". The cause was opencode 1.18.30
(Homebrew) crashing in `SystemPrompt.environment` (`TypeError: undefined is not
an object (evaluating 'a.name')`, in `~/.local/share/opencode/log/opencode.log`)
before any request was sent. It crashes for every model and with an empty HOME.
OpenRouter and the ~/.zprofile key were fine; opencode 1.18.29 and 1.18.32 both
work.

## Greenhouse: same-named workspaces across roots (2026-09-25)

Greenhouse always scanned several roots, but everything was keyed by the bare
directory name: a second root's `foo/` was dropped silently, would have shared
the `evolve-foo` tmux session, and tools, backtest DB and price data came from
the first root that had them. Now each workspace and tool has a `key`
(`greenhouse/src/core/roots.ts`): the first root in configured order keeps the
plain name, and later duplicates get `name@<shortest distinguishing root
suffix>`. So a single-root setup and the trading-strategies TUI's shared
`evolve-<dir>` naming are unchanged. Sessions, stars, selection and IPC use
`key`. Backtests (`<root>/data/backtest-results.db`) and buy&hold prices
(`<root>/data/raw`) are read per row from its own root. The same directory
reached twice (listed root that is also a subdir of another root) is
de-duplicated by realpath. Known cost: reordering roots can re-key a
duplicate, which orphans (does not kill) its running tmux session. The TUI
cannot see `name@root` sessions.

## Greenhouse launches workspace sessions niced; inference-all is not (2026-09-25)

Follow-on to the evaluator `nice` config (a2d9ea0). Greenhouse now prefixes
every workspace session launch with `nice -n 10` (`NICE` in
`greenhouse/src/core/state.ts`): the evolution claude, the adhoc claude, the
plain shell, and the `backtest-all` tool. Niceness is inherited, so claude's
subagents, codex, and evaluators all run niced; the evaluators' own `nice`
config stacks on top (the OS caps the total at 20). The one exception is the
`inference-all` tool session, which runs at normal priority because production
signals are time-critical. The prefix goes on the command itself, not on the
tmux server, because tmux sessions inherit priority from the server. Caveat:
a process can't lower its niceness without root, so inference-all started by
hand from a niced Greenhouse shell stays niced. Run it from the tool tab or a
normal terminal. Sessions that were already running before this change keep
their old priority until they are restarted.

## Greenhouse root switcher (2026-09-25)

With 2+ roots, a header dropdown (All roots, then one entry per root) narrows
the list/grid, totals and tool buttons to one root. This lets one server run
trading and predictive-model evolutions side by side without mixing them in
one list. The choice persists as prefs `rootFilter` ('' = All).
`core/roots.ts activeRootFilter` ignores a saved filter that is no longer a
configured root, so removing a root never blanks the fleet. Native
notifications still fire for every root, so a hidden root's stuck session still
alerts. The options come from the fleet payload's `roots` (the roots actually
scanned, EG_ROOTS-aware), not saved prefs. Chosen over one window per root:
same outcome for about a third of the work, with no per-window state.

## OpenRouter ideation sources run through `claude -p`, not opencode (2026-09-25)

`plugin/scripts/ideate_branch.py` runs grok
as `claude -p --bare --model <slug> --tools Read,Grep,Glob --effort <e>` (read-only tools: with none, Grok stops after "I'll inspect the leader..." and returns no JSON) with the prompt
on stdin and the routing env Spaces uses for its claude/grok route
(`anthropicEndpointEnv` in Spaces `core/launch.ts`):
`ANTHROPIC_BASE_URL=https://openrouter.ai/api`, `ANTHROPIC_AUTH_TOKEN=<key>`,
`ANTHROPIC_API_KEY=""` (if set, it takes precedence over AUTH_TOKEN), and
`ANTHROPIC_MODEL`, `ANTHROPIC_DEFAULT_{OPUS,SONNET,HAIKU}_MODEL`, and
`CLAUDE_CODE_SUBAGENT_MODEL` all set to the slug. That is 8 vars. The key is read
from `~/.zprofile` (the personal key), never the session env. Grok gets
`--effort max`. Claude Code warns that the slug is not in its model catalog;
that warning is harmless for one-shot prompts. The reason for the switch is
that opencode was an extra dependency that broke on its own (1.18.30, entry
above), while the claude CLI is always present.

## Shift+Enter in Greenhouse terminals sends ESC+CR (2026-10-07)

xterm.js sends Shift+Enter as a bare CR, the same as Enter, so claude
submitted instead of adding a line. The renderer's custom key handler
(`core/terminalKeys.ts terminalKeyOverride`) now sends ESC+CR (meta-Enter)
for an unmodified-otherwise Shift+Enter, swallows its keypress/keyup, and
leaves plain Enter alone. The kitty CSI-u form (`ESC[13;2u`) was rejected:
a raw-mode probe behind a real tmux 3.7 client showed tmux (extended-keys on)
downgrades it to a plain CR for a pane app that has not asked for extended
keys, while ESC+CR arrives byte-for-byte. Claude's composer treats ESC+CR as
"insert newline". Open sessions pick this up after `./run-greenhouse`.

## Greenhouse Root column under All roots (2026-10-07)

With 2+ roots and the switcher on All roots, the list view shows a `Root`
column right of Name (task 4). It holds the last path element of the row's
configured root (`core/roots.ts rootColumnLabel`); a root that is itself a
workspace shows its own last element, matching `inRoot`. The column hides when
one root is selected or only one root exists (`showRootColumn`), because the
switcher then already says which root you are looking at. The value is the
plain basename, not the `name@label` disambiguator, as asked; two roots with the
same basename therefore look alike in this column (hover shows the full path).
It sorts ascending by default, like Name.

## Grok ideation source moves to Grok 4.7 (2026-10-13)

The 1/6 Grok ideation roll now runs OpenRouter `x-ai/grok-4.7` instead of
`x-ai/grok-4.6` (task 5). The slug is in `OPENROUTER_MODELS` in
`plugin/scripts/ideate_branch.py`; OpenRouter's model list carried
`x-ai/grok-4.7` on this date. Everything else stays the same: the 3/6 opus,
2/6 codex, 1/6 grok split, `--effort max`, the `claude -p` route, and the
re-roll-on-failure rule. Earlier entries that name Grok 4.6 are historical.

## Fable 5.1 returns to the ideation roll (2026-10-16)

The ideation roll now draws from four sources: 2/6 Opus 5.5 high, 1/6 Fable 5.1
high, 2/6 GPT-6 Astra xhigh, 1/6 Grok 4.7 max. Fable's slot comes out of Opus's
old 3/6. Opus still beats Fable on benchmarks (the Sept 23 swap stands). Fable is
back because it is a bigger, different model and may produce different ideas,
the same reason Grok holds a slot. It runs at high, not xhigh as it did before
Sept 23. Fable branches use their own pinned agent, `plugin/agents/ideator-fable.md`,
which is the same as `ideator.md` with `model: fable`. `ideate_branch.py
--source fable` only writes the prompt file, as `opus` does (`SUBAGENT_SOURCES`).
Re-roll on failure is unchanged. Ideas are tagged `idea-LLM=fable`. Plugin 0.3.7.

## Gemini 4 Argon joins the ideation roll via Antigravity (2026-10-18)

The roll is now 2/6 Opus 5.5 high, 1/6 Fable 5.1 high, 1/6 GPT-6 Astra xhigh,
1/6 Gemini 4 Argon high, 1/6 Grok 4.7 max. Argon took one of Astra's two slots:
Google claims Argon beats Astra, and this puts that claim against Astra on the
same branches. Opus keeps two slots as the proven source.

Argon runs through Google's Antigravity CLI, `agy`, not OpenRouter. On this
date, OpenRouter's `google/gemini-4-argon` through the `claude -p` route
reported success with an empty result at every effort level, while Grok on the
same route answered. The `gemini` CLI is retired by Google (`UNSUPPORTED_CLIENT`,
"migrate to Antigravity"). `agy` bakes effort into the model ID
(`gemini-4-argon-low|medium|high`); high is the top tier.

`agy -p` takes the prompt as an argv value, and prompts run to ~300KB, so
`ideate_branch.py` sends it on stdin as one stream-json event,
`{"event":"user","message":{"role":"user","content":...}}`, and reads the
`result` event's `response`. Read-only is `--sandbox` with the default
permission mode: a write attempt errors and reads still work. Reads are limited
to the working directory plus `--add-dir` directories, and when a read is denied
the turn ends with an empty answer. So the workspace's parent is added: candidates
import shared modules from it (`trading-strategies/orthogonal_signals.py`), and
codex's read-only sandbox can read there too. Shell commands stay denied, and the
prompt opens with a preface that points Argon at its file tools; without the
preface, its first `ls` was refused and it gave up. `--mode plan`
returns an empty response, so it is not used. `agy` must be signed in (run it
once interactively). Re-roll on failure is unchanged; a failed branch re-rolls
over the other sources. Ideas are tagged `idea-LLM=argon`. Plugin 0.3.9.

## Fable 5.2 gets the largest ideation share (2026-11-10)

The roll is now an 8-sided die: 1/8 Opus 5.5 high, 3/8 Fable 5.2 high, 2/8 GPT-6
Astra xhigh, 1/8 Gemini 4 Argon high, 1/8 Grok 4.7 max. The operator's reasons:
Fable 5.2 has more current ideas than the older models, and Fable already
matched Opus on the boards. Measured over every trading-strategies board while
Opus, Fable, Astra and Grok were all rolled (Oct 16 - Nov 9), the share of
scored ideas that set a new board best was Fable 12.3% (n=666), Opus 11.3%
(n=1467), Astra 8.4% (n=677), Grok 7.2% (n=195). Argon had 45 scored ideas and
4 beat their parent, too few to judge, so it keeps one slot. These are
walk-forward wins on the older Fable, not out-of-sample results. The
`ideator-fable` agent pins the `fable` alias, so it runs whichever Fable that
alias resolves to.

## GLM, Kimi and Qwen removed from the plugin (2026-11-15)

The plugin's unrolled OpenRouter ideation sources `glm`, `kimi` and `qwen` are gone from
`OPENROUTER_MODELS` in `plugin/scripts/ideate_branch.py`. `ENABLED_SOURCES` never included
them, so no generation used them; they only answered a hand-typed `--source`. `carbon`
(Gemini 4 Carbon) is now the one wired-but-unrolled OpenRouter source. Plugin coding
never used them: it is codex GPT-5.6 Luna first, with the Opus coder judging and falling back.
Adding a source back is a model slug plus an `ENABLED_SOURCES` entry. The `claude-evolve`
command's ideation list (`DEFAULT_LLM_IDEATE` in `lib/config.sh`) still names them. Plugin 0.3.11.

## The CLI codes the way the plugin does (2026-11-15)

`claude-evolve run` / `run-noideate` used to pick a coder at random from
`DEFAULT_LLM_RUN` in `lib/config.sh`: 13 slots of cheap models (ollama glm/qwen/minimax/
gemma, two `kimi-coder`, glm-zai, qwen-coder, minimax). Sonnet, codex Terra-medium
and Gemini 3.1 Pro came in only after syntax or validation failures. The operator found
Kimi errors in a `run-noideate` log. The defaults are now `run: codex-coding`
(GPT-5.6 Luna, max effort, `-s workspace-write`, the same as `code_with_codex.py`) and
`run_escalation: opus` (Opus, `--effort medium`, the same as `agents/coder.md`). When
the primary finishes without changing the file, the worker now goes straight to Opus
with a clean parent copy, as the plugin does. Before, it retried the primary list for
up to 10 backoff rounds. Outages (`AIError`) still get the backoff.

Changing the defaults was not enough on its own. `LLMBandit.load()` re-added every model
found in a workspace's `llm_bandit.json`, and `select_model()` chose among all of them,
so a model removed from the config kept being picked. All 51 trading-strategies
workspaces carried `kimi-coder`, and some carried models no longer in `ai-cli.sh` at
all (`kimi-k2.5`, `gpt-5-codex`, `glm-5`, `codex-oss-local`). Saved stats for a model
that is not configured are now dropped on load (`plugin/tests/test_legacy_bandit_models.py`).

AI CLIs now get `stdin=DEVNULL`, because `codex exec` appends stdin to its prompt and
hangs on an inherited pipe. `lib/` gained an empty `__init__.py`: as a namespace package
it lost to `plugin/lib` whenever both were on `sys.path`, and the full
`plugin/tests` run failed at collection. CLI ideation (`DEFAULT_LLM_IDEATE`) is unchanged
for now. npm 1.15.0.


## Greenhouse terminals: wheel and PgUp scroll via tmux mouse on (2026-11-15)

Task 1111: the mouse wheel and PgUp/PgDown did nothing in Greenhouse's Claude panes. The
earlier design (no wheel handler, tmux `mouse off`) assumed claude always runs in the
alternate screen with mouse tracking and that xterm would forward the wheel to it. With
`mouse off`, tmux never turns on mouse reporting in the xterm client, so the wheel was
never reported at all. And when claude draws in the normal screen, its transcript is in
tmux pane history, which xterm (`scrollback: 0`) cannot see.

Now `SessionHost` sets `mouse on` as a session option (`set-option -t <sess>`) on every
Greenhouse session at start and again on attach, which also covers sessions adopted from
before the change or started by the trading-strategies TUI. It is never set with `-g`:
the operator's other tmux sessions keep their own setting. tmux's default wheel binding
then forwards the wheel to an app with mouse tracking (fullscreen claude), or enters
copy-mode over pane history. The renderer intercepts unmodified PageUp and calls
`session:pageUp`. Main reads `#{alternate_on} #{pane_in_mode}`. In the normal screen and
outside copy-mode it runs `copy-mode -e -u`; otherwise it forwards the key. The decision
is pure in `core/terminalKeys.ts` (`pageUpAction`, `parsePaneState`). PageDown passes
through: copy-mode pages down on its own binding and `-e` leaves at the bottom.

Trade-off: with tmux owning the mouse, a plain drag selects in tmux, not natively in xterm.
xterm runs with `macOptionClickForcesSelection`, so Option-drag still makes a native
selection. Attaching to the same session from the operator's own terminal also gets mouse
on. Not verified live: the build sandbox cannot reach the tmux socket, so a person with a
real wheel and a live claude session has to confirm it.

## Detail page: the year-returns chart also draws CAGR (2026-11-16, task 1116)

The per-generation "Year returns & CAGR by generation" chart draws one line per
`return_YYYY` column and, last, the overall CAGR (`yearly_return`) of the same
best-of-generation row (`yearRow`). `core/csv.ts` `yearChartColumns` picks the columns.
CAGR is added only when the CSV has year columns: `yearRow` exists only for generations
whose best candidate carries return_YYYY data, so CAGR alone never draws the chart. The
CAGR line uses the neutral `--text` colour so it reads as the long-run trend, not one more
year.

## Plugin: coder findings go to the next generation's ideators (2026-12-02, task 1458)

Agents share measured results, not untested ideas. A coder that learns something the CSV
does not show appends one sentence to `<workspace>/findings.jsonl` with
`evolve_csv.py add-finding <id> <kind> <text>`. The script, not the coder, copies the
candidate's description, status, score and parent score from the CSV. `context` returns
the newest 100 findings and `ideate_branch.build_prompt` puts them in every strategy's
prompt as untrusted data, so every idea source reads them.

The kinds are `inert`, `failed`, `unclear` and `mechanism` (`FINDING_KINDS` in
`plugin/scripts/evolve_common.py`). `inert` is refused unless the candidate's score
equals its parent's. There is no kind for "this value scored best": that is tuning by
replay on the scored data. `score.py` prints `parent_score` so the coder can see an
inert result without another call.

Ideation branches stay isolated from each other. The reason for the design: in "The
Amazing Effectiveness of Agent Teams" (arXiv:2611.09798) the teams that won posted
measured wins and failures, and a larger shared channel did worse. Not measured here
yet: whether findings raise the rate of new board bests. Pinned by
`plugin/tests/test_coder_findings.py`.

## Gemini 4 Neon takes Argon's ideation slot (2026-12-05)

The roll is a d8: 1/8 Opus 5.5 high, 3/8 Fable 5.2 high, 2/8 GPT-6.2 Astra xhigh,
1/8 Gemini 4 Neon xhigh, 1/8 Grok 4.7 max. Source `neon` replaces `argon` in
`ENABLED_SOURCES` (`plugin/scripts/ideate_branch.py`). The operator asked for Neon
because users rate it well. It took Argon's slot, not a new one, because `agy` 1.5.25
no longer offers `gemini-4-argon-*`: every `argon` roll failed with "model not
recognized" and re-rolled. `agy` bakes effort into the model ID
(`gemini-4-neon-low|medium|high|xhigh`), and xhigh is Neon's top tier. Neon runs on
the normal `agy` sign-in, unlike Carbon on `agy` (see the Carbon note on paid GCP).
Neon uses the same `agy` route Argon used (stdin stream-json, `--sandbox`, workspace
parent in `--add-dir`, file-tools preface; see the Argon entry above). Ideas are
tagged `idea-LLM=neon`, and old rows keep `argon`. Plugin 0.3.12.

## GPT-6.3 Astra takes the codex ideation slot (2026-12-11)

The codex source runs `gpt-6.3-astra` at xhigh (`CODEX_MODEL` in
`plugin/scripts/ideate_branch.py`). It keeps the same 2/8 share of the d8 roll. The
model ID is pinned with `codex exec -m`, so a new Astra release reaches ideation only
when this constant changes; Codex's own default model is not used. The ID came from
Codex CLI 0.177.1's model list (`~/.codex/models_cache.json`), and a one-word
`codex exec -m gpt-6.3-astra` call at xhigh answered. Ideas stay tagged
`idea-LLM=codex`. The legacy CLI does not use Astra. Plugin 0.3.13.

## Opus 5.6 and Fable 5.2 share the ideation roll evenly; tags name the release (2026-12-21)

The roll is a d8: 2/8 Opus 5.6 high, 2/8 Fable 5.2 high, 2/8 GPT-6.3 Astra xhigh, 1/8
Gemini 4 Neon xhigh, 1/8 Grok 4.7 max. This replaces the 1/8 Opus, 3/8 Fable split of
2026-11-10. Compared within the same generation on the trading-strategies boards, a scored
Opus idea beat a Fable idea 54% of the time (95% range 50-59%, 169 generations) and an
Astra idea 57% (54-60%, 310 generations); Fable against Astra was even (49%, 44-55%, 118
generations). Those ideas came from earlier releases, and the scores are walk-forward, so
they say nothing direct about Opus 5.6. Weak evidence the other way: in the 15 generations
with an Argon idea, Fable set a new best on 28% of 65 ideas and Opus on 19% of 54.

`idea-LLM` now records the release: `opus-5.6`, `fable-5.2`, `astra-6.3`, `neon-4`,
`grok-4.7`, `carbon-4` (`IDEA_TAGS` in `plugin/scripts/ideate_branch.py`). Rows written
before this keep `opus`, `fable`, `codex`, `neon` and `grok`. So that a tag stays true, the
ideator agents pin exact model IDs (`claude-opus-5-6`, `claude-fable-5-2`) instead of the
`opus` and `fable` aliases: a new release reaches ideation only when the agent file and its
tag change. The coder agent still uses the `opus` alias. `append-ideas` rejects an idea with
no tag; it used to label it `opus`. Since plugin 0.3.15 it also rejects a blank or
non-text tag. Pinned by `plugin/tests/test_idea_version_tags.py`. Plugin 0.3.14.

## Ideators see as much of the board as fits; clean-start ideas see none of it (2026-12-27)

**What was wrong.** Every source got the last 260,000 characters of existing descriptions,
each cut at 500, and the last 40,000 of `BRIEF-notes.md`. On the 81 live boards, 56 were over
the description cap and a typical one of those lost 79% of its ideas. Opus and Fable saw less
still: their prompt file (about 410,000 characters) is over the Read tool's 256 KB limit, so
the first Read failed and they sampled it with `sed` and `grep`. Of 30 ideators sampled, none
read all of it; 20 measured saw a median of 36-44%, and 2 of the 20 saw the top performers in full.

**Reading.** A subagent's long prompt is now written in parts of `READ_PART` characters, each
one whole Read. The script prints the `agent_prompt` that names them, and `<out>.prompt.txt` holds
the same list, so a session running an older skill reaches every part without a restart. The history comes
last in the prompt, after the BRIEF, leaders, notes and findings.

**History budgets.** `DESC_BUDGET` and `NOTES_BUDGET` in `plugin/scripts/ideate_branch.py` are
per source: 800,000 / 150,000 characters for Opus (1,000,000 before 0.3.18: it peaked at 666K tokens,
1K short of compacting in a 700K window), 340,000 / 40,000 for Fable, 600,000 / 80,000
for Neon, and 340,000 / 40,000 for Astra and Grok. Fable first had Opus's budget (0.3.16).
On GLD generation 145 both Fable ideators read all of it, but Claude Code compacted them twice on
the way, so they wrote ideas from a short summary: 1 idea of 8 slots, at $16 and $19 a branch. The
auto-compact window is a setting per model (`modelSettings` in the user's Claude settings): Opus had
700K, Fable `auto`, which since Claude Code 2.1.334 means 400K and compacts at about 367K. An agent
file can only lower it. Fixed in 0.3.17. This text is about 2.3 characters per token. Astra
has 272K tokens in Codex by default; `model_context_window` can raise it to 872K, at double the
input price past 272K. A board over its budget has every description shortened to one common
length first, down to `DESC_MIN_CLIP`; only then do the oldest drop. The biggest board (17,071
ideas) still drops most.

**One line per idea.** Recent descriptions run to thousands of characters, so fitting a board meant
cutting every one mid-sentence. `summarize_ideas.py` now has Haiku write one line (about 120
characters) for each description over 200, once, into `idea-summaries.jsonl` beside the CSV. Haiku sees
the parent's description too and writes what changed, not what the whole algorithm does. The key is
a hash of the text, so an edited description gets a new one. The prompt lists
`ID < parent | score stats | summary`. The stats are `idea_stats`: by default the ones Greenhouse shows,
less `return_2026`, the trading boards' pass/fail holdout. Each idea's full text is in the folder
that ideators read (next paragraph). A long idea with no summary shows its first 500 characters, so a failed Haiku call
costs detail, never a generation. `idea_summaries: false` and `idea_scores: false` turn the parts off.
Pinned by `plugin/tests/test_idea_history.py`. Plugin 0.3.18.

**No held-out results for ideators.** 2026 is the trading boards' pass/fail holdout, and until Dec 27 2026
ideators saw it: in old descriptions, the notes, findings, and by opening `evolution.csv` (102 of 401 Claude
runs that week read `return_2026`). Now `evolve_csv.py context` filters everything it hands over
(`scripts/holdout.py`), Haiku reads the recent notes once for what the rules miss
(`scripts/notes_filter.py`), and `scripts/reading_room.py` keeps a cleaned copy of each board under
`/tmp/evolve-read`: code with its comments filtered, the CSV without `return_2026` or refusal reasons, notes,
BRIEF, findings and idea texts, and no price or equity files. Every source is pointed at that copy, and Codex,
Neon and Grok start in it. This is a filter, not a lock: Opus, Fable and Codex still run code, so they can check an
idea, and they can still open the board itself or its 2026 prices. The prompt tells them not to. The operator chose
this over a full lock (Dec 28 2026), which took their shell away. The project's CLAUDE.md still reaches Opus and Fable too.
The parts of a prompt stay beside `--out`. A board that launches its own models gives them only that folder, so
there the copy is `room/` beside `--out` too.
A board whose CSV has no column for the period keeps its refusal reasons, because none is about the holdout. A holdout veto,
a refusal and a crash all read `no score`, since naming the veto gives the result away one bit at a time.
The board's own files are not touched, and the evaluator and promotion still use the held-out years. Config
`holdout` names the first held-out year (default 2026), and every later year is held out with it, up to three
years past today: 2027 results come in from January 1 2027 and judge winners too. Half-years and quarters count
("H1 27", "Q1 2027", "1Q27"). `holdout: ""` turns the filter off. A real-board test left about 1 leaked phrase in 5 of
the ones known before it, in the oldest notes and a few descriptions. What it cannot remove: parents are
chosen among candidates that passed 2026, so the search still leans that way a little. Opus and Fable
still get the repo's recent commit messages, so keep results out of those. Pinned by `plugin/tests/test_holdout.py`. Plugin 0.3.19, later years 0.3.20.

**Clean start.** `clean_start` ideas per generation (default 0, so a board opts in;
taken from `hill_climbing`, so the total is unchanged) see only the leader's code, the BRIEF and a target
score, the leader's plus `clean_start_stretch` (5%). The script refuses extra context for
them, and an external source runs in an empty directory. They are tagged `<source>+clean` in
`idea-LLM`. The reason: in Paradigm's "Swarm Scaling Laws" (Dec 2026) a fresh agent given only
the best code found structural breakthroughs in 27.8% of tries, and one that also inherited the
old workspace in none. That was one optimization puzzle and leftover scripts, not idea lists,
so whether it holds here is what the tag is for. On 44 of 56 boards the whole top 10 descends
from one root, which is why it is worth testing.

Compare the two paths within a generation: the share of ideas that beat the board's best by at
least 1%. That rate was about 7% on trading boards before generation 41, so seeing it double
takes about 300 scored ideas a side. Pinned by `plugin/tests/test_history_budget.py` and
`test_clean_start.py`. Plugin 0.3.16.
