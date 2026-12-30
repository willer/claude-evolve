#!/usr/bin/env python3
"""
Shared workspace resolution for claude-evolve plugin scripts.

AIDEV-NOTE: The plugin is fully self-contained — the CSV/sandbox engine lives in
../lib (stdlib-only) and this module does its own config resolution. No npm
package, no pip install, nothing outside the plugin dir is required at runtime.
Config resolution is deliberately simple: no global ~/.config merge, just the
workspace config.yaml.
"""

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from holdout import Holdout

# Make the engine importable as `lib.*` (it lives in this plugin, self-contained).
PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

# AIDEV-NOTE: The plugin is deliberately stdlib-only so it runs with any Python
# the workspace happens to have, with no pip install. If PyYAML is present we
# use it; otherwise a minimal parser handles the simple config.yaml shape
# (flat scalars + one level of nesting, the only shape claude-evolve emits).
try:
    import yaml  # type: ignore

    def _parse_yaml(text: str) -> dict:
        return yaml.safe_load(text) or {}
except ImportError:
    def _coerce(val: str):
        v = val.strip()
        if (len(v) >= 2) and v[0] in "\"'" and v[-1] == v[0]:
            return v[1:-1]
        low = v.lower()
        if low in ("true", "yes"):
            return True
        if low in ("false", "no"):
            return False
        if low in ("null", "~", ""):
            return None
        try:
            return int(v)
        except ValueError:
            pass
        try:
            return float(v)
        except ValueError:
            pass
        return v

    def _parse_yaml(text: str) -> dict:
        """Minimal YAML-subset parser: top-level keys + 2-space nested maps."""
        root: dict = {}
        stack = [(-1, root)]  # (indent, container)
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].rstrip() if "#" in raw and not _in_quotes(raw) else raw.rstrip()
            if not line.strip():
                continue
            indent = len(line) - len(line.lstrip(" "))
            if ":" not in line:
                continue
            key, _, rest = line.lstrip().partition(":")
            key = key.strip()
            while stack and indent <= stack[-1][0]:
                stack.pop()
            parent = stack[-1][1]
            rest = rest.strip()
            if rest == "":
                child: dict = {}
                parent[key] = child
                stack.append((indent, child))
            else:
                parent[key] = _coerce(rest)
        return root

    def _in_quotes(line: str) -> bool:
        # Conservative: only strip comments when no quote precedes the '#'.
        idx = line.find("#")
        if idx == -1:
            return False
        prefix = line[:idx]
        return prefix.count('"') % 2 == 1 or prefix.count("'") % 2 == 1


# The stats ideators see beside an earlier idea's score, when the board has the column: the ones
# Greenhouse shows, less return_2026. That year is the trading boards' pass/fail holdout, and an
# ideator that sees it can tune to it. A board sets its own list with `idea_stats`.
IDEA_STATS = ["yearly_return", "return_2025", "sharpe", "max_drawdown"]
# The first held-out year. Ideators never see a result for it or any later year. A board sets its own with `holdout`.
HOLDOUT = "2026"


@dataclass
class Workspace:
    """Resolved paths + settings for one evolution workspace."""
    config_path: Path
    evolution_dir: Path
    csv_path: Path
    algorithm_path: Path
    evaluator_path: Path
    brief_path: Path
    output_dir: Path
    python_cmd: str
    timeout_seconds: int
    nice: int
    sandbox_enabled: bool
    memory_limit_mb: int
    cpu_limit_seconds: int
    num_elites: int
    total_ideas: int
    strategies: dict
    clean_start_stretch: float
    idea_summaries: bool
    idea_scores: bool
    idea_stats: list
    holdout: Holdout
    novel_intents: dict
    intents_path: Path
    max_workers: int
    worker_max_candidates: int
    auto_ideate: bool
    min_completed_for_ideation: int


def find_config(working_dir: str = None, config_path: str = None) -> Path:
    """
    Locate config.yaml. Resolution order:
      1. explicit --config
      2. <working_dir>/config.yaml  (and bare working_dir that IS a config.yaml)
      3. $CLAUDE_EVOLVE_CONFIG
      4. ./evolution/config.yaml
      5. ./config.yaml
    """
    if config_path:
        p = Path(config_path)
        if not p.exists():
            raise FileNotFoundError(f"Config not found: {p}")
        return p.resolve()

    if working_dir:
        wd = Path(working_dir)
        cand = wd if wd.name == "config.yaml" else wd / "config.yaml"
        if cand.exists():
            return cand.resolve()
        raise FileNotFoundError(f"Config not found in working dir: {cand}")

    env = os.environ.get("CLAUDE_EVOLVE_CONFIG")
    if env and Path(env).exists():
        return Path(env).resolve()

    for cand in (Path("evolution/config.yaml"), Path("config.yaml")):
        if cand.exists():
            return cand.resolve()

    raise FileNotFoundError(
        "No config.yaml found. Pass --working-dir, or run from a directory "
        "containing evolution/config.yaml or config.yaml."
    )


def load_workspace(working_dir: str = None, config_path: str = None) -> Workspace:
    """Load and resolve a workspace from its config.yaml."""
    cfg = find_config(working_dir, config_path)
    data = _parse_yaml(cfg.read_text())

    base = cfg.parent

    def resolve(rel: str) -> Path:
        p = Path(rel)
        return (p if p.is_absolute() else base / p).resolve()

    out_dir_rel = data.get("output_dir", "") or ""
    output_dir = base.resolve() if not out_dir_rel else resolve(out_dir_rel)

    sandbox = data.get("sandbox", {}) or {}
    ideation = data.get("ideation_strategies", data.get("ideation", {})) or {}
    parallel = data.get("parallel", {}) or {}

    # AIDEV-NOTE: novel-intent quota (2026-07-31). Reserves slices of the
    # novel_exploration slots for named intents so a population can't drift into a
    # monoculture of whatever the fitness function prices cheapest. The harness is
    # DOMAIN-AGNOSTIC: intent names and counts come from `novel_intent_<name>` keys
    # under ideation_strategies, and each name's meaning (the rule text injected
    # into ideator prompts) must be defined in the workspace's intents file (an
    # "## Ideation intents" section; `intents_file` key, default = the BRIEF).
    # No configured intents -> no quota -> behavior unchanged.
    novel_n = int(ideation.get("novel_exploration", 3))
    novel_intents = {}
    remaining = novel_n
    for key, val in ideation.items():
        if key.startswith("novel_intent_"):
            name = key[len("novel_intent_"):]
            count = max(0, min(int(val), remaining))
            novel_intents[name] = count
            remaining -= count

    # AIDEV-NOTE: clean-start ideas (2026-12-27) take the LAST hill-climbing slots, so the total and
    # every other strategy's ID range stay as they were. Off unless the board's config asks for it, so a
    # board that is already running does not change what it does with its slots.
    hill = int(ideation.get("hill_climbing", 5))
    clean = max(0, min(int(ideation.get("clean_start", 0)), hill))

    intents_rel = data.get("intents_file", ideation.get("intents_file", "")) or ""

    return Workspace(
        config_path=cfg,
        evolution_dir=base.resolve(),
        csv_path=resolve(data.get("csv_file", data.get("evolution_csv", "evolution.csv"))),
        algorithm_path=resolve(data.get("algorithm_file", "algorithm.py")),
        evaluator_path=resolve(data.get("evaluator_file", "evaluator.py")),
        brief_path=resolve(data.get("brief_file", "BRIEF.md")),
        output_dir=output_dir,
        python_cmd=data.get("python_cmd", "python3"),
        timeout_seconds=int(data.get("timeout_seconds", 600)),
        nice=int(data.get("nice", 10)),
        sandbox_enabled=bool(sandbox.get("enabled", True)),
        memory_limit_mb=int(sandbox.get("memory_limit_mb", data.get("memory_limit_mb", 0))),
        cpu_limit_seconds=int(sandbox.get("cpu_limit_seconds", 0)),
        num_elites=int(ideation.get("num_elites", 3)),
        total_ideas=int(ideation.get("total_ideas", 15)),
        novel_intents=novel_intents,
        intents_path=resolve(intents_rel) if intents_rel else resolve(data.get("brief_file", "BRIEF.md")),
        clean_start_stretch=float(ideation.get("clean_start_stretch", 0.05)),
        idea_summaries=bool(ideation.get("idea_summaries", True)),
        idea_scores=bool(ideation.get("idea_scores", True)),
        idea_stats=list(ideation.get("idea_stats", IDEA_STATS) or []),
        holdout=Holdout(data.get("holdout", HOLDOUT)),
        strategies={
            "novel_exploration": int(ideation.get("novel_exploration", 3)),
            "hill_climbing": hill - clean,
            "clean_start": clean,
            "structural_mutation": int(ideation.get("structural_mutation", 3)),
            "crossover_hybrid": int(ideation.get("crossover_hybrid", 4)),
        },
        max_workers=int(parallel.get("max_workers", 4)),
        worker_max_candidates=int(data.get("worker_max_candidates", 3)),
        auto_ideate=bool(data.get("auto_ideate", True)),
        min_completed_for_ideation=int(data.get("min_completed_for_ideation", 3)),
    )


# AIDEV-NOTE: Coder findings (2026-12-02). A coder appends what it MEASURED about one
# candidate to <evolution_dir>/findings.jsonl (`evolve_csv.py add-finding`); ideation
# prompts carry the newest ones (ideate_branch.build_prompt). The kinds are facts about
# mechanism only. There is deliberately no kind for "value X scored best": that is tuning
# by replay on the scored data (see NO_REPLAY_TUNING in ideate_branch.py).
FINDING_KINDS = {
    "inert": "the change did not alter behaviour on the evaluated data: it scored exactly as its parent",
    "failed": "the candidate crashed or failed evaluation for the stated cause",
    "unclear": "the idea could not be built as described, for the stated reason",
    "mechanism": "a fact about how the code behaves, seen in the code or the evaluator's output",
}


def parent_performance(csv, based_on_id: str) -> str:
    """Score of a candidate's primary parent as the CSV holds it; '' when it has none."""
    parent = (based_on_id or "").split(",")[0].strip()
    if not parent:
        return ""
    return (csv.get_candidate_info(parent) or {}).get("performance", "")


def add_workspace_args(parser):
    """Add the standard --working-dir / --config options to an argparse parser."""
    parser.add_argument("--working-dir", help="Path to the evolution workspace (dir containing config.yaml)")
    parser.add_argument("--config", help="Explicit path to config.yaml")
