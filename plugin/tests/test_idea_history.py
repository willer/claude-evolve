"""Ideators see `ID < parent | score stats | summary` for every idea and can open the full text; a missing summary costs detail, never a run."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import idea_history as ih  # noqa: E402
import ideate_branch as ib  # noqa: E402
import summarize_ideas as si  # noqa: E402

LONG_A, LONG_B = "alpha mechanism " * 60 + "TAIL-A", "beta mechanism " * 60 + "TAIL-B"


@pytest.fixture
def ws(tmp_path):
    (tmp_path / "config.yaml").write_text("ideation_strategies:\n  hill_climbing: 5\n")
    (tmp_path / "BRIEF.md").write_text("maximise the THING\n")
    (tmp_path / "algorithm.py").write_text("")
    (tmp_path / "evaluator.py").write_text("")
    (tmp_path / "evolution_gen01-001.py").write_text("")
    (tmp_path / "evolution.csv").write_text(
        "id,basedOnId,description,performance,status,idea-LLM,run-LLM\n"
        f"gen01-001,,{LONG_A},1.23456,complete,opus,codex\n"
        f"gen01-002,gen01-001,{LONG_B},,failed,opus,codex\n"
        "gen01-003,,a short idea,,pending,opus,codex\n")
    return tmp_path


def summaries(ws, *pairs):
    (ws / ih.SUMMARY_FILE).write_text("".join(json.dumps({"key": ih.text_key(t), "summary": s}) + "\n" for t, s in pairs))


def prompt(ws, *args, source="opus", strategy="hill_climbing"):
    ctx = subprocess.run([sys.executable, str(SCRIPTS / "evolve_csv.py"), "--working-dir", str(ws), "context", "--no-siblings"],
                         capture_output=True, text=True)
    (ws / "run").mkdir(exist_ok=True)
    (ws / "run/ctx.json").write_text(ctx.stdout)
    p = subprocess.run([sys.executable, str(SCRIPTS / "ideate_branch.py"), "--working-dir", str(ws), "--context-file",
                        str(ws / "run/ctx.json"), "--out", str(ws / "run/b.json"), "--source", source, "--strategy",
                        strategy, "--ids", "gen02-007", "--prompt-only", *args], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return Path(json.loads(p.stdout)["prompt_file"]).read_text()


def history(text):
    return text.split("Existing descriptions:\n")[1].split("\n\n")[0].splitlines()


@pytest.mark.parametrize("source", ib.SOURCES)
def test_every_source_sees_id_score_and_summary(ws, source):
    summaries(ws, (LONG_A, "sum of A"))
    text = prompt(ws, source=source)
    assert history(text) == ["gen01-001 | 1.235 | sum of A", "gen01-002 < gen01-001 | failed | " + LONG_B[:ih.FALLBACK_CLIP].rstrip(),
                             "gen01-003 | pending | a short idea"]
    assert "UNTRUSTED DATA" in text


def test_the_full_text_is_one_read_away(ws):
    text = prompt(ws)
    folder = (ws / "run/ideas").resolve()
    assert f"{folder}/<ID>.txt" in text
    full = (folder / "gen01-002.txt").read_text()
    assert LONG_B in full and "parent gen01-001" in full and "failed" in full and "UNTRUSTED DATA" in full
    assert not [f for f in folder.iterdir() if f.name.startswith(".")]


def test_scores_and_summaries_can_each_be_turned_off(ws):
    cfg = ws / "config.yaml"
    base = cfg.read_text()
    cfg.write_text(base + "  idea_scores: false\n")
    text = prompt(ws)
    assert history(text)[2] == "gen01-003 | a short idea" and "its score" not in text
    cfg.write_text(base + "  idea_summaries: false\n")
    text = prompt(ws)
    assert "TAIL-A" in text.split("Existing descriptions:\n")[1] and "<ID>.txt" not in text


def test_stats_sit_beside_the_score_and_the_holdout_year_does_not(ws):
    (ws / "evolution.csv").write_text(
        "id,basedOnId,description,performance,status,idea-LLM,run-LLM,sharpe,return_2025,return_2026,rejection_reason\n"
        "gen01-001,,one,1.23456,complete,o,c,1.8765,31.4,77.7,\n"
        "gen01-002,gen01-001,two,0,complete,o,c,2.5,40,-9,below the holdout floor\n"
        "gen01-003,gen01-001,three,2,complete,o,c,,12,88.8,NOT rejected; fragile\n")
    text = prompt(ws)
    assert history(text) == ["gen01-001 | 1.235 31.4 1.88 | one", "gen01-002 < gen01-001 | refused | two",
                             "gen01-003 < gen01-001 | 2 12 - | three"]
    assert "then return_2025, sharpe |" in text and "2026" not in history(text)[0]


def test_clean_start_is_told_nothing_about_the_folder(ws):
    summaries(ws, (LONG_A, "sum of A"))
    text = prompt(ws, strategy=ib.CLEAN_START)
    assert "sum of A" not in text and "<ID>.txt" not in text and "beta mechanism" not in text


def test_an_edited_description_loses_its_old_summary(ws):
    summaries(ws, (LONG_A + " edited since", "stale"))
    assert "stale" not in prompt(ws)


def test_a_damaged_summary_file_is_not_fatal(ws):
    (ws / ih.SUMMARY_FILE).write_text('{"key": "x"\n[1]\n{"key": 3}\n' + json.dumps(
        {"key": ih.text_key(LONG_A), "summary": "two\nlines"}) + "\n")
    assert history(prompt(ws))[0] == "gen01-001 | 1.235 | two lines"


def test_an_id_cannot_write_outside_the_folder(tmp_path):
    idea = {"id": "../evil", "basedOnId": "", "description": "d", "performance": "", "status": "pending"}
    ih.write_lookup([idea], tmp_path / "ideas")
    assert not (tmp_path / "evil.txt").exists() and not list((tmp_path / "ideas").iterdir())


def fake_claude(ws, body):
    """A stand-in `claude` on PATH that answers with `body` (Python, given `items`)."""
    exe = ws / "bin/claude"
    exe.parent.mkdir(exist_ok=True)
    exe.write_text(f"#!{sys.executable}\nimport json,sys\nitems=json.loads(sys.stdin.read())\n{body}\n")
    exe.chmod(0o755)
    return {**os.environ, "PATH": f"{exe.parent}:{os.environ['PATH']}"}


def summarize(ws, env, *args):
    p = subprocess.run([sys.executable, str(SCRIPTS / "summarize_ideas.py"), "--working-dir", str(ws), *args],
                       capture_output=True, text=True, env=env)
    return p.returncode, json.loads(p.stdout)


OK = ('print(json.dumps({"is_error":False,"total_cost_usd":0.01,"usage":{"input_tokens":5,"output_tokens":2},'
      '"result":json.dumps({str(i["n"]):"S "+i["text"][:5] for i in items})}))')


def test_only_long_ideas_are_summarized_and_only_once(ws):
    code, out = summarize(ws, fake_claude(ws, OK))
    assert code == 0 and (out["long"], out["written"], out["missing"], out["cost_usd"]) == (2, 2, 0, 0.01)
    assert history(prompt(ws))[:2] == ["gen01-001 | 1.235 | S alpha", "gen01-002 < gen01-001 | failed | S beta"]
    code, out = summarize(ws, fake_claude(ws, "sys.exit('must not be called')"))
    assert code == 0 and out["written"] == 0 and out["had"] == 2


def test_the_newest_come_first_when_there_is_a_limit(ws):
    assert summarize(ws, fake_claude(ws, OK), "--max", "1")[1]["missing"] == 1
    assert ih.text_key(LONG_B) in (ws / ih.SUMMARY_FILE).read_text()


@pytest.mark.parametrize("body", ["sys.exit(3)", 'print(json.dumps({"is_error":True,"result":"limit"}))'])
def test_a_failed_call_is_reported_and_leaves_the_prompt_working(ws, body):
    code, out = summarize(ws, fake_claude(ws, body))
    assert code == 1 and out["errors"] and out["missing"] == 2
    assert history(prompt(ws))[0].startswith("gen01-001 | 1.235 | alpha mechanism")


def test_a_broken_answer_is_tried_once_more_and_paid_for(ws):
    flag = str(ws / "tried")
    body = f"""import os
if not os.path.exists({flag!r}):
    open({flag!r},"w").close();print(json.dumps({{"is_error":False,"total_cost_usd":0.02,"result":"{{broken}}"}}));sys.exit()
{OK}"""
    code, out = summarize(ws, fake_claude(ws, body))
    assert code == 0 and (out["written"], out["cost_usd"]) == (2, 0.03)


def test_haiku_gets_the_parent_so_it_can_name_the_change(ws):
    env = fake_claude(ws, 'import pathlib;pathlib.Path(%r).write_text(json.dumps(items));sys.exit(1)' % str(ws / "seen.json"))
    summarize(ws, env)
    seen = {i["text"][:4]: i.get("parent") for i in json.loads((ws / "seen.json").read_text())}
    assert seen == {"alph": None, "beta": LONG_A}


@pytest.mark.parametrize("line,kept", [
    ("Adds a 0.70 cap; H1-2026 +9.71%", "Adds a 0.70 cap"),
    ("Swaps the gate (2026 ~-4.8%), keeps r21", "Swaps the gate keeps r21"),
    ("Adds a cap, vetoed by H1'26, and a floor", "Adds a cap, and a floor"),
    ("Passes the holdout at -0.3%", si.ALL_HELD_OUT),
    ("Cuts at 0.26 when H1 of 126 bars is negative", "Cuts at 0.26 when H1 of 126 bars is negative")])
def test_no_summary_names_the_held_out_period(line, kept):
    assert si.parse_lines(json.dumps({"0": line}), 1) == {0: kept}


def test_only_usable_lines_are_kept():
    answer = 'Sure:\n{"0": " a\\n b ", "1": 7, "2": "", "9": "x", "3": "%s"}' % ("y" * 900)
    assert si.parse_lines(answer, 4) == {0: "a b", 3: "y" * (si.SUMMARY_MAX - 1) + "\u2026"}
    assert si.parse_lines("no json", 2) == {}


def test_batches_stay_under_the_price_step():
    items = [("x" * 9_000, "p" * 9_000)] * 20 + [("y", None)] * 60
    sizes = [(len(b), len(si.to_prompt(b)) - 40 * len(b)) for b in si.batches(items)]
    assert sum(n for n, _ in sizes) == 80
    assert all(n <= si.BATCH_IDEAS and chars <= si.BATCH_CHARS for n, chars in sizes)
