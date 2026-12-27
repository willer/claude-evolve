"""Clean-start ideas see the leader's code, the BRIEF and a target score, and nothing about the past.

They exist to be compared with the ideas that see the whole history, so what they must NOT see
matters as much as what they do, and every one must be tagged.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import ideate_branch as ib  # noqa: E402
from evolve_common import load_workspace  # noqa: E402

OLD_IDEA, NOTE, FINDING = "SECRET-OLD-IDEA", "SECRET-NOTE", "SECRET-FINDING"
LEADER_CODE = "def signal(x):\n    return x * 2  # LEADER-CODE\n"


def run(script, ws, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), "--working-dir", str(ws), *args],
                          capture_output=True, text=True)


@pytest.fixture
def ws(tmp_path):
    (tmp_path / "config.yaml").write_text("ideation_strategies:\n  hill_climbing: 5\n")
    (tmp_path / "BRIEF.md").write_text("maximise the THING\n")
    (tmp_path / "BRIEF-notes.md").write_text(NOTE)
    (tmp_path / "algorithm.py").write_text("# BASELINE-CODE\n")
    (tmp_path / "evaluator.py").write_text("")
    (tmp_path / "evolution_gen01-001.py").write_text(LEADER_CODE)
    (tmp_path / "evolution.csv").write_text(
        "id,basedOnId,description,performance,status,idea-LLM,run-LLM\n"
        f"gen01-001,,{OLD_IDEA} one,2.0,complete,opus,codex\n"
        f"gen01-002,,{OLD_IDEA} two,1.0,complete,opus,codex\n")
    (tmp_path / "findings.jsonl").write_text(json.dumps({"id": "gen01-001", "kind": "mechanism", "finding": FINDING}) + "\n")
    return tmp_path


def branch(ws, *args, source="opus", strategy=ib.CLEAN_START):
    ctx = ws / "ctx.json"
    p = run("evolve_csv.py", ws, "context", "--no-siblings")
    assert p.returncode == 0, p.stderr
    ctx.write_text(p.stdout)
    out = ws / "o.json"
    p = run("ideate_branch.py", ws, "--context-file", str(ctx), "--out", str(out), "--source", source,
            "--strategy", strategy, "--ids", "gen02-007,gen02-008", "--prompt-only", *args)
    return p, out


def test_prompt_holds_the_code_the_brief_and_the_target_and_no_history(ws):
    p, out = branch(ws)
    assert p.returncode == 0, p.stderr
    prompt = Path(json.loads(out.read_text())["prompt_file"]).read_text()
    for wanted in (LEADER_CODE, "maximise the THING", "gen02-007, gen02-008", "Aim for 2.1 or better",
                   ib.NO_REPLAY_TUNING):
        assert wanted in prompt
    for hidden in (OLD_IDEA, NOTE, FINDING, "gen01-002"):
        assert hidden not in prompt
    # The control: the ordinary branch on the same board does show all of it.
    _, out = branch(ws, strategy="structural_mutation")
    prompt = Path(json.loads(out.read_text())["prompt_file"]).read_text()
    assert all(h in prompt for h in (OLD_IDEA, NOTE, FINDING, "gen01-002"))


@pytest.mark.parametrize("source", ib.SOURCES)
def test_clean_ideas_are_tagged_and_others_are_not(ws, source):
    assert json.loads(branch(ws, source=source)[1].read_text())["idea_llm"] == ib.IDEA_TAGS[source] + "+clean"
    plain = branch(ws, source=source, strategy="hill_climbing")[1]
    assert json.loads(plain.read_text())["idea_llm"] == ib.IDEA_TAGS[source]


@pytest.mark.parametrize("score,target", [(2.0, 2.1), (-2.0, -1.9), (0.0, 0.0)])
def test_target_is_above_the_leader_for_any_sign(score, target):
    assert ib.clean_target(score, 0.05) == pytest.approx(target)


def test_a_zero_leader_gets_a_target_in_words():
    ctx = {"top_performers": [{"id": "gen01-001", "performance": 0.0}], "brief": "b"}
    assert "Aim for a clear step above that" in ib.build_clean_prompt(ctx, ["gen02-007"], "code", 0.05)


@pytest.mark.parametrize("extra", [["--extra", "try X"], ["--frame", "crudest"], ["--intents", '{"gen02-007":"a"}']])
def test_nothing_else_can_be_slipped_in(ws, extra):
    p, _ = branch(ws, *extra)
    assert p.returncode != 0 and "clean_start" in p.stderr


def test_a_leader_with_no_code_file_fails_loud(ws):
    (ws / "evolution_gen01-001.py").unlink()
    p, _ = branch(ws)
    assert p.returncode != 0 and "no code file for the leader gen01-001" in p.stderr


def test_a_baseline_leader_uses_the_starting_algorithm(ws):
    csv = ws / "evolution.csv"
    csv.write_text(csv.read_text().replace("gen01-001,,", "baseline-000,,"))
    _, out = branch(ws)
    assert "BASELINE-CODE" in Path(json.loads(out.read_text())["prompt_file"]).read_text()


@pytest.mark.parametrize("config,hill,clean", [
    ("", 5, 0), ("  clean_start: 2\n", 3, 2), ("  clean_start: 9\n", 0, 5), ("  clean_start: -1\n", 5, 0)])
def test_slots_come_out_of_hill_climbing(ws, config, hill, clean):
    (ws / "config.yaml").write_text("ideation_strategies:\n  hill_climbing: 5\n" + config)
    s = load_workspace(str(ws)).strategies
    assert (s["hill_climbing"], s["clean_start"]) == (hill, clean)
    assert list(s) == ["novel_exploration", "hill_climbing", "clean_start", "structural_mutation", "crossover_hybrid"]
    assert sum(s.values()) == 15


def test_an_external_clean_branch_runs_away_from_the_workspace(ws, monkeypatch):
    seen = {}

    def fake(source, prompt_file, workdir, timeout, lookup):
        assert lookup is None
        seen["dir"], seen["files"] = Path(workdir), list(Path(workdir).iterdir())
        return 0, '[{"id":"gen02-007","basedOnId":"gen01-001","description":"d"}]', ""

    _, out = branch(ws)
    monkeypatch.setattr(ib, "run_external", fake)
    monkeypatch.setattr(sys, "argv", ["x", "--working-dir", str(ws), "--context-file", str(ws / "ctx.json"), "--out",
                                      str(out), "--source", "grok", "--strategy", "clean_start", "--ids", "gen02-007"])
    ib.main()
    assert seen["files"] == [] and ws not in (seen["dir"], *seen["dir"].parents)
    assert json.loads(out.read_text())["ideas"][0]["basedOnId"] == "gen01-001"
