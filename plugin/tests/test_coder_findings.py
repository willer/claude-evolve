"""Coder findings reach the next generation's ideation prompts.

A coder learns things the CSV does not hold: the change was inert, the evaluator crashed
for a named reason, the description could not be built as written. `add-finding` appends
that to <workspace>/findings.jsonl with the measured scores taken from the CSV (never from
the caller), `context` hands the newest findings to ideation, and `build_prompt` puts them
in the prompt file that every idea source reads.
"""
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import ideate_branch  # noqa: E402


def _workspace(tmp_path: Path) -> Path:
    (tmp_path / "config.yaml").write_text('algorithm_file: "algorithm.py"\nevaluator_file: "evaluator.py"\n')
    (tmp_path / "BRIEF.md").write_text("maximise the score\n")
    (tmp_path / "evolution.csv").write_text(
        "id,basedOnId,description,performance,status,idea-LLM,run-LLM\n"
        "gen01-001,,first idea,1.5,complete,opus,codex\n"
        "gen02-001,gen01-001,raise the clamp from 2 to 3,1.5,complete,fable,codex\n"
        "gen02-002,gen01-001,read a column that is not there,,failed,grok,opus\n")
    return tmp_path


def _csv(ws: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPTS / "evolve_csv.py"), "--working-dir", str(ws), *args],
                          capture_output=True, text=True)


def test_finding_is_stored_with_scores_from_the_csv(tmp_path):
    ws = _workspace(tmp_path)
    out = _csv(ws, "add-finding", "gen02-001", "inert", "the clamp never binds:\nvalues stay below 2")
    assert out.returncode == 0, out.stderr

    rows = [json.loads(line) for line in (ws / "findings.jsonl").read_text().splitlines()]
    assert len(rows) == 1
    row = rows[0]
    assert (row["id"], row["basedOnId"], row["kind"]) == ("gen02-001", "gen01-001", "inert")
    assert row["finding"] == "the clamp never binds: values stay below 2"  # one line per finding
    assert (row["performance"], row["parent_performance"], row["status"]) == ("1.5", "1.5", "complete")


def test_findings_flow_through_context_into_every_strategy_prompt(tmp_path):
    ws = _workspace(tmp_path)
    assert _csv(ws, "add-finding", "gen02-001", "inert", "the clamp never binds").returncode == 0
    assert _csv(ws, "add-finding", "gen02-002", "failed", "KeyError: no vwap column in the frame").returncode == 0

    out = _csv(ws, "context", "--no-siblings")
    assert out.returncode == 0, out.stderr
    ctx = json.loads(out.stdout)
    assert [f["id"] for f in ctx["findings"]] == ["gen02-001", "gen02-002"]

    for strategy in ideate_branch.STRATEGIES:
        prompt = ideate_branch.build_prompt(ctx, strategy, ["gen03-001"], None, {}, "")
        assert "gen02-001 (parent gen01-001) [inert] score 1.5 vs parent 1.5 — the clamp never binds" in prompt
        assert ("gen02-002 (parent gen01-001) [failed] no score vs parent 1.5 — KeyError: no vwap column "
                "in the frame | idea: read a column that is not there") in prompt
        assert "UNTRUSTED" in prompt.split("gen02-001 (parent gen01-001) [inert]")[0].rsplit("\n\n", 1)[-1]


def test_prompt_has_no_findings_block_when_there_are_none(tmp_path):
    ws = _workspace(tmp_path)
    ctx = json.loads(_csv(ws, "context", "--no-siblings").stdout)
    assert ctx["findings"] == []
    prompt = ideate_branch.build_prompt(ctx, "hill_climbing", ["gen03-001"], None, {}, "")
    assert ideate_branch.FINDINGS_HEAD not in prompt


def test_context_keeps_only_the_newest_findings(tmp_path):
    ws = _workspace(tmp_path)
    limit = 100
    with (ws / "findings.jsonl").open("w") as fh:
        for i in range(limit + 5):
            fh.write(json.dumps({"id": f"gen02-{i:03d}", "basedOnId": "gen01-001", "kind": "inert",
                                 "finding": f"note {i}", "status": "complete",
                                 "performance": "1.5", "parent_performance": "1.5"}) + "\n")
    ctx = json.loads(_csv(ws, "context", "--no-siblings").stdout)
    assert len(ctx["findings"]) == limit
    assert ctx["findings"][-1]["finding"] == f"note {limit + 4}"
    assert ctx["findings"][0]["finding"] == "note 5"


def test_bad_findings_are_refused_and_nothing_is_written(tmp_path):
    ws = _workspace(tmp_path)
    out = _csv(ws, "add-finding", "gen09-999", "mechanism", "no such candidate")
    assert out.returncode != 0 and "not in evolution.csv" in out.stderr
    out = _csv(ws, "add-finding", "gen02-001", "mechanism", "   ")
    assert out.returncode != 0 and "empty" in out.stderr
    # There is no kind for "this value scored best": that is tuning by replay.
    out = _csv(ws, "add-finding", "gen02-001", "best-value", "0.7 scored best")
    assert out.returncode != 0 and "invalid choice" in out.stderr
    assert not (ws / "findings.jsonl").exists()


def test_inert_is_refused_unless_the_csv_shows_the_parents_score(tmp_path):
    ws = _workspace(tmp_path)
    with (ws / "evolution.csv").open("a") as fh:
        fh.write("gen02-003,gen01-001,halve the lookback,1.7,complete,codex,codex\n")
    for cid in ("gen02-003", "gen02-002", "gen01-001"):  # moved the score, no score, no parent
        out = _csv(ws, "add-finding", cid, "inert", "nothing changed")
        assert out.returncode != 0 and "inert needs a score equal to the parent's" in out.stderr
    assert not (ws / "findings.jsonl").exists()


def test_score_reports_the_parents_score(tmp_path):
    ws = _workspace(tmp_path)
    (ws / "config.yaml").write_text('algorithm_file: "algorithm.py"\nevaluator_file: "evaluator.py"\n'
                                    "sandbox:\n  enabled: false\n")
    (ws / "evaluator.py").write_text("print(1.5)\n")
    (ws / "evolution_gen02-001.py").write_text("def f():\n    return 1\n")
    (ws / "evolution_gen01-001.py").write_text("def f():\n    return 1\n")

    def score(cid):
        out = subprocess.run([sys.executable, str(SCRIPTS / "score.py"), "--working-dir", str(ws), cid],
                             capture_output=True, text=True)
        assert out.returncode == 0, out.stdout + out.stderr
        return json.loads(out.stdout.strip().splitlines()[-1])

    assert score("gen02-001")["parent_score"] == 1.5
    assert score("gen01-001")["parent_score"] is None
