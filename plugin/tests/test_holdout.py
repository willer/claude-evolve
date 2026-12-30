"""No held-out result reaches an ideator: not in a prompt and not in the copy of the board it is given.

The strings follow the ways 2026 results are really written on boards, with made-up names and figures. The board's own
files must come through unchanged, because winners are still judged on them.
"""
import csv
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
SCRIPTS = PLUGIN / "scripts"
sys.path.insert(0, str(SCRIPTS))
import ideate_branch as ib  # noqa: E402
from holdout import REMOVED, Holdout  # noqa: E402
from idea_history import text_key  # noqa: E402
from notes_filter import without  # noqa: E402
from reading_room import clean_rows  # noqa: E402

H = Holdout("2026")
# (text, the held-out figure that must go, something that must stay)
LEAKS = [
    ("maxDD -13.3%   2025 +22.0%   2026 +20.6%", "20.6", ""),
    ("2025 +41.2%, 2026 +19.3%. Engagement: executed exposure path differs", "19.3", "executed exposure path differs"),
    ("onto gen12-003 (4.1234, 2025 +91%, 2026 +43%, i.e. gen12-004's rung)", "43%", "gen12-003"),
    ("Negative return in H1 2026 holdout: -12.46%", "12.46", ""),
    ("(gen11-011) scored 0.0, vetoed at H1-2026 -12.3%, because it fired", "12.3", "because it fired"),
    ("gen11-012 (alpha +1.23pp, H1-2026 -0.37% -> vetoed by 0.37pp)", "0.37", "alpha +1.23pp"),
    ("(the strongest holdout-passer: H1-2026 +8.62%, 2025 +34.1%)", "8.62", "2025 +34.1%"),
    ("7 rows died at -12.6% in H1-2026 after the +56% 2025 run", "12.6", ""),
    ("2026 YTD: -6.78% vs GLD -6.48% = -0.41pp, on its ONE executed trim", "6.78", "on its ONE executed trim"),
    ("NEVER FIRED IN 2026, holdout -12.27%", "12.27", ""),
    ("gen13-005 (5.123401, holdout +42.7%, steady across years)", "42.7", "steady across"),
    ("WF 3.711 vs champ 4.188, return_2026 1.135 vs 1.07)", "1.135", "WF 3.711"),
    ("return_2025 = 0.4782 and return_2026 = 0.23456 to the digit", "0.23456", "return_2025 = 0.4782"),
    ("trades 1234, return_2026 0.27103681218126206. Against that control", "0.2710", "Against that control"),
    ("return_2026 falling 0.6544 -> 0.4714, a real holdout cost", "0.4714", ""),
    ("return_2026 went 0.67 -> 0.64 over the run", "0.64", ""),
    ("2026 10.45% -> 10.88% with pain 3.24 -> 2.74", "10.88", ""),
    ("governor REJECTED (2026-H1 holdout -7.1%: the half-size rule", "7.1", "governor REJECTED"),
    ("fitness rose 48% while the 2026 return fell by two thirds", "two thirds", "fitness rose 48%"),
    ("(over-cut, killed alpha to -28% 2026, pain still 21.3)", "28%", "pain still 21.3"),
    ("gen13-009 = 5.166943 @ +82.14%: A FRONTIER ADVANCE", "82.14", "gen13-009 = 5.166943"),
    ("It beats gen13-010 (4.715 @ +71.23%) on score AND holdout", "71.23", "It beats gen13-010"),
    ("target alpha ~+0.67%, 2026 ~-5.9%.", "5.9", "target alpha ~+0.67%"),
    ("leverage gear = 0 (pain 22, failed the 2026 gate)", "failed", "pain 22"),
    ("either negative 2025 return or H1-2026 gate failure", "gate failure", ""),
    ("every previous score gain since gen13 cost holdout", "cost holdout", ""),
    ("made +4.1% from Jan to Jul 2026", "4.1", ""),
    ("Trend helps, and on H1-2026\nit lost -12.27% before the cap.\nKeep the cap.", "12.27", "Keep the cap."),
    ("- rung 0.70 held\n- 2026 +8.62%\n- keep r21", "8.62", "- keep r21"),
    ("the 2026-01-01 to 2026-07-31 window returned -3.2%", "3.2", ""),
]
# The board's own return_2026 values, and phrasings that a first version of the filter let through on real notes (figures made up).
VALUES = [0.8831535364538501, 0.68728, 0.2753, 1.1246805802631157, 0.6624]
MISSED = [
    ("H1-2026 was bad: strategy -6.77% vs GLD -3.06%", "6.77", ""),
    ("in H1-2026 it did ~3.4pp WORSE than B&H. All vetoed to 0.0.", "3.4pp", ""),
    ("All vetoed to 0.0. Next idea.", "vetoed", "Next idea."),
    ("gen13-014 +42.7% -> gen13-005 +42.7% -> gen13-013 +27.5%", "42.7", "gen13-014"),
    ("gen14-010 (+6.3%): inversion of the entry rule", "6.3", "inversion of the entry rule"),
    ("gen15-009 at 3.52/+71.6%, gen15-010 at 5.91/+74.4%", "71.6", "gen15-009 at 3.52"),
    ("gen19-001 was also scored today (1.1246805802631157)", "1.12468", "gen19-001 was also scored today"),
    ("gen20-002 (0.51076 / 0.68728 / 14.5011)", "0.68728", ""),
    ("the run came back at +66.24 pp", "66.24", ""),
    ("parent 0.883154; board-frozen 0.8831535364538501", "0.88315", ""),
    ("-> gen21-015 (0.2753) -> gen21-007", "0.2753", "gen21-007"),
    ("(gen22-008 at 0.6624 / 22.52)", "0.6624", ""),
    ("up 88.32% there", "88.32", ""),
    ("gain has **ZERO out-of-sample support**", "ZERO", ""),
    ("It is the only rule measured that raises true out-of-sample return", "raises", ""),
    ("All three have the best true-OOS on the board:", "best", ""),
    ("pin gen23-001 beats the WF leader ~3.4x OOS", "3.4x", ""),
    ("deploy unchanged 2025-01-02 -> 2026-07-15: +41.61% total, CAGR 20.65%, maxDD -15.92%", "41.61", ""),
    ("deploy unchanged 2025-01-02 -> 2026-07-15: +41.61% total, CAGR 20.65%, maxDD -15.92%", "15.92", ""),
    ("It misses the gate by 0.37pp.", "0.37", ""),
    ("a half-size book does NOT pass the return veto", "NOT pass", ""),
    ("which passed both gates at 4.06884", "passed both", ""),
    ("one day of lag cut the 2022-26 edge to Sharpe 0.24", "0.24", ""),
]


@pytest.mark.parametrize("text,figure,stays", MISSED)
def test_phrases_the_first_filter_missed(text, figure, stays):
    clean = Holdout("2026", VALUES).redact(text)
    assert figure not in clean and stays in clean and REMOVED in clean


KEPT = [
    "(peak age ~9 at its first ytd<=-7% bar)",
    "walk-forward OOS windows start in 2015",
    "the gate opens when both gates agree",
    "0.6 of the book / 3 sessions, then -5% stop",
    "the pre-2026-08-01 downloader tz-converted daily bars",
    "Since the 2026-10-05 restamp the standalone zz > 2.7 primary fires",
    "TNX feed changed 2026-03-14, so use DGS10",
    "VETOED while any external letter crossed upward",
    "a volatility veto gate blocks re-entry at 0.26 for 126 bars",
    "WF-only; embargo before any pin.",
    "score 0.8266 with 2025 +31% and drawdown -9.1%",
    "buys @ 0.45 of target",
    "fits the state on sessions from 2007 to 2026",
]


@pytest.mark.parametrize("text,figure,stays", LEAKS)
def test_a_held_out_result_goes_and_the_rest_stays(text, figure, stays):
    clean = H.redact(text)
    assert figure not in clean and stays in clean and REMOVED in clean


@pytest.mark.parametrize("text", KEPT)
def test_dates_and_ordinary_trading_words_stay(text):
    assert H.redact(text) == text


def moved(text, year):
    return text.replace("2026", year).replace("2022-26", f"2022-{year[-2:]}")


@pytest.mark.parametrize("year", ["2027", "2028"])
@pytest.mark.parametrize("text,figure,stays", [c for c in LEAKS + MISSED if moved(c[0], "") != c[0]])
def test_every_later_year_is_held_out_too(text, figure, stays, year):
    clean = H.redact(moved(text, year))
    assert figure not in clean and stays in clean and REMOVED in clean


@pytest.mark.parametrize("text", [moved(t, "2027") for t in KEPT] + [
    "sell half when Q4 28% of days are down", "it re-enters after 1h30", "a 'top 27' cut", "uses 2048 paths and 2,027 bars", "a cutoff of 0.2027 and a floor of -1.2028", "a cutoff of 0.2026", "a weight of 0.28-H2 and 0.26 H1",
    "the 1987 crash and 2008", "Q3 27.5 is the median", "2025 +31% and 2024 +12%"])
def test_later_dates_and_ordinary_numbers_stay(text):
    assert H.redact(text) == text


@pytest.mark.parametrize("when", ["In Q1 2027", "In Q1 27", "In 1Q27", "In 27Q1", "In H1 27", "In H1-2027", "In 27-H1", "In 1H27", "In '27",
                                  "In 2027", "In Q3 2026", "In Q3'26", "In Q1/28", "To 31.12.2027", "By 1.2.2026"])
def test_half_years_and_quarters_are_the_held_out_period(when):
    assert H.redact(f"Uses r21. {when} it made +8%.") == f"Uses r21. {REMOVED}"


def test_the_held_out_years_move_on_with_the_calendar(monkeypatch):
    class Later(date):
        @classmethod
        def today(cls):
            return cls(2033, 1, 1)
    monkeypatch.setattr("holdout.date", Later)
    later = Holdout("2026")
    assert "+8%" not in later.redact("In 2033 it made +8%.") and later.hidden_column("return_2033") and "+8%" in later.redact("In 2025 it made +8%.")


def test_a_rule_keeps_its_other_limits_and_the_next_sentence():
    assert "worst-year turnover >5.43" in H.redact("worst-year turnover >5.43 or negative 2025/H1-2026 = refuse")
    assert "11, 87 and the tercile are inherited" in H.redact("H1-2026 gate failure. 11, 87 and the tercile are inherited")


def test_a_plain_number_that_equals_a_held_out_percent_stays():
    assert Holdout("2026", VALUES).redact("pain 66.24 and rung 27.53") == "pain 66.24 and rung 27.53"


def test_a_board_that_records_no_held_out_result_keeps_its_own_gate_verdicts_and_refusal_reasons():
    rows = [{"id": "gen01-001", "basedOnId": "", "description": "Rule B misses both gates narrowly.", "performance": "0",
             "status": "complete", "rejection_reason": "turnover over 6"}]
    board = H.for_board(rows)
    assert clean_rows(rows, board) == rows and "2026 +9%" not in board.redact("made 2026 +9%")
    rows[0]["return_2026"] = "-0.03"
    assert "gates" not in str(clean_rows(rows, H.for_board(rows))) and "turnover" not in str(clean_rows(rows, H.for_board(rows)))


def test_a_haiku_quote_is_found_across_line_breaks_and_markdown():
    piece = "Keep r21. The rule is **live\n# there** and it `loses` there. | gen1 | 2.4 |"
    assert without(piece, "The rule is live there and it loses there") == f"Keep r21. {REMOVED}. | gen1 | 2.4 |"
    assert without(piece, "gen1 | 2.4") == piece.replace("gen1 | 2.4", REMOVED) and without(piece, "**") == piece


def test_a_held_out_number_in_code_is_blanked_and_the_code_still_runs():
    code = 'NOTE = "return_2026_expected=0.213579 lag=3"\nx = {"return_2026": -0.31, "lag": 0.25}\nR_2026 = "0.9311"\nSTART_2026 = "2026-01-01"\n'
    clean, scope = H.redact_code(code), {}
    assert "0.2135" not in clean and "0.31" not in clean and "0.93" not in clean and '"lag": 0.25' in clean and '"2026-01-01"' in clean
    exec(clean, scope)


def test_a_table_loses_its_held_out_column():
    table = "| id | score | 2025 | 2026 |\n|---|---|---|---|\n| gen1-001 | 0.8 | 31% | 9.7% |\nafter"
    clean = H.redact(table)
    assert "9.7" not in clean and "31%" in clean and "|---|---|---|---|" in clean and clean.endswith("after")


def test_a_table_row_about_the_holdout_loses_its_figures():
    clean = H.redact("| id | alpha | why |\n|---|---|---|\n| gen1-001 | **-0.37%** | 2026 gate, by 0.37pp |\n| gen1-002 | +1.2% | pain |")
    assert "0.37" not in clean and "gen1-001" in clean and "| +1.2% | pain |" in clean


def test_only_comments_and_docstrings_of_code_change():
    code = ('"""Doc. 2026 made +9%. Uses r21."""\nEND = "2026-07-31"\nx = 1  # keep\n'
            'def f():\n    """2026 -3%\n    second"""\n    y = "holdout"  # H1-2026 was +7.7%\n    return 2026\n')
    clean = H.redact_code(code)
    assert not any(n in clean for n in ("+9%", "-3%", "7.7"))
    assert 'END = "2026-07-31"' in clean and 'y = "holdout"' in clean and "return 2026" in clean and "Uses r21." in clean
    scope = {}
    exec(clean, scope)
    assert scope["f"]() == 2026


def test_code_that_does_not_parse_still_loses_its_comments():
    assert "9%" not in H.redact_code("def f(:\n  x = 1 # 2026 +9%\n")


def test_an_empty_period_turns_the_filter_off():
    off = Holdout("")
    assert off.redact("2026 +9%") == "2026 +9%" and not off.hidden_column("return_2026")


BAD = ["77.7", "88.8", "66.6", "55.5", "44.4", "33.3", "22.2"]


@pytest.fixture
def ws(tmp_path):
    board = tmp_path / "boards" / "gld"
    board.mkdir(parents=True)
    (board.parent / "shared_mod.py").write_text("# H1-2026 gave +33.3%\nZ = 3\n")
    (board / "config.yaml").write_text("ideation_strategies:\n  hill_climbing: 5\n")
    (board / "BRIEF.md").write_text("Beat gold. The leader made 2026 +22.2%.\n")
    (board / "BRIEF-notes.md").write_text("gen01-001 is best, H1-2026 +44.4%. Trend helps.\n")
    (board / "algorithm.py").write_text("A = 1\n")
    (board / "evaluator.py").write_text("HOLDOUT_START = '2026-01-01'\n")
    (board / "evolution_gen01-001.py").write_text("# 2026: +77.7%\nX = 1\n")
    (board / "evolution_gen01-002.py").write_text("X = 2\n")
    (board / "evolution.csv").write_text(
        "id,basedOnId,description,performance,status,idea-LLM,run-LLM,sharpe,return_2025,return_2026,rejection_reason\n"
        "gen01-001,,rule A with 2026 +77.7%,1.5,complete,o,c,1.8,31.4,77.7,\n"
        "gen01-002,gen01-001,rule B,0,complete,o,c,2.5,40,-88.8,Negative return in H1 2026 holdout: -88.8%\n"
        "gen01-003,gen01-001,rule C,,failed,o,c,,,,\n"
        "gen01-004,gen01-001,rule D,,pending,o,c,,,,\n")
    (board / "findings.jsonl").write_text(json.dumps(
        {"id": "gen01-002", "basedOnId": "gen01-001", "description": "rule B", "kind": "mechanism", "status": "complete",
         "performance": "0.0", "parent_performance": "1.5", "finding": "it lost 66.6% in H1-2026, so it was vetoed"}) + "\n")
    (board / "equity").mkdir()
    (board / "equity/gen01-001.csv").write_text("2026-07-31,55.5\n")
    return board


def branch(ws, *args, source="opus", strategy="hill_climbing"):
    run = ws.parent / "run-1"
    run.mkdir(exist_ok=True)
    ctx = subprocess.run([sys.executable, str(SCRIPTS / "evolve_csv.py"), "--working-dir", str(ws), "context"],
                         capture_output=True, text=True)
    assert ctx.returncode == 0, ctx.stderr
    (run / "ctx.json").write_text(ctx.stdout)
    p = subprocess.run([sys.executable, str(SCRIPTS / "ideate_branch.py"), "--working-dir", str(ws), "--context-file",
                        str(run / "ctx.json"), "--out", str(run / "b.json"), "--source", source, "--strategy", strategy,
                        "--ids", "gen02-007", "--prompt-only", *args], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout), run


def everything_under(folder):
    return "\n".join(f.read_text() for f in Path(folder).rglob("*") if f.is_file())


@pytest.mark.parametrize("source", ib.SOURCES)
@pytest.mark.parametrize("strategy", ["hill_climbing", ib.CLEAN_START])
def test_no_held_out_figure_reaches_any_source(ws, source, strategy):
    before = {f: f.read_bytes() for f in ws.rglob("*") if f.is_file()}
    extra = [] if strategy == ib.CLEAN_START else ["--extra", "gen01-001 made 2026 +77.7%; try trend"]
    out, run = branch(ws, *extra, source=source, strategy=strategy)
    seen = everything_under(run) + everything_under(os.environ["EVOLVE_READ_ROOT"])
    assert [b for b in BAD if b in seen] == []
    assert strategy == ib.CLEAN_START or "try trend" in Path(out["prompt_file"]).read_text()
    after = {f: f.read_bytes() for f in ws.rglob("*") if f.is_file()}
    assert before == {f: b for f, b in after.items() if f.name != ".evolution.csv.lock"} or before.items() <= after.items()
    assert b"-88.8" in (ws / "evolution.csv").read_bytes()


def test_no_2027_figure_reaches_an_ideator(ws):
    """The same board in 2027: every place that held a 2026 figure has one for 2027 as well."""
    for f in [*ws.rglob("*.md"), *ws.rglob("*.py"), ws / "findings.jsonl", ws / "evolution.csv", ws.parent / "shared_mod.py"]:
        f.write_text(f.read_text().replace("2026", "2027"))
    text = "gen01-001 was rebuilt with a slower exit. " * 9
    with (ws / "evolution.csv").open("a") as fh:
        fh.write(f"gen01-005,gen01-001,{text},1.2,complete,o,c,1.1,20,55.5,\n")
    (ws / "idea-summaries.jsonl").write_text(json.dumps({"key": text_key(text), "summary": "slower exit; Q1 2027 +66.6%"}) + "\n")
    out, run = branch(ws, "--extra", "gen01-001 made Q1 27 +77.7%; try trend")
    seen = everything_under(run) + everything_under(out["room"])
    assert [b for b in BAD if b in seen] == [] and "slower exit" in Path(out["prompt_file"]).read_text()
    assert "return_2027" not in (Path(out["room"]) / "evolution.csv").read_text() and "2026 and later" in Path(out["prompt_file"]).read_text()
    assert "-88.8" in (ws / "evolution.csv").read_text()


def test_a_veto_looks_like_any_other_idea_with_no_score(ws):
    out, _ = branch(ws)
    room = Path(out["room"])
    rows = {r["id"]: r for r in csv.DictReader((room / "evolution.csv").open())}
    assert "return_2026" not in rows["gen01-001"] and "rejection_reason" not in rows["gen01-001"]
    assert rows["gen01-001"]["performance"] == "1.5" and rows["gen01-001"]["sharpe"] == "1.8"
    vetoed, crashed = ({k: v for k, v in rows[i].items() if k not in ("id", "description")} for i in ("gen01-002", "gen01-003"))
    assert vetoed == crashed and vetoed["status"] == "no score"
    text = Path(out["prompt_file"]).read_text()
    assert "gen01-002 < gen01-001 | no score | rule B" in text and "gen01-003 < gen01-001 | no score | rule C" in text
    assert "gen01-004 < gen01-001 | pending | rule D" in text and "[mechanism] no score vs parent 1.5" in text


def summarize(ws, answer):
    """Run summarize_ideas.py with a stand-in `claude` that answers the notes check with `answer`."""
    exe = ws.parent / "bin/claude"
    exe.parent.mkdir(exist_ok=True)
    exe.write_text(f"#!{sys.executable}\nimport json,sys\nopen({str(ws.parent / 'asked')!r},'a').write(sys.stdin.read()+chr(0))\n"
                   f"print(json.dumps({{'is_error':False,'total_cost_usd':0.01,'result':{answer!r}}}))\n")
    exe.chmod(0o755)
    p = subprocess.run([sys.executable, str(SCRIPTS / "summarize_ideas.py"), "--working-dir", str(ws)], capture_output=True,
                       text=True, env={**os.environ, "PATH": f"{exe.parent}:{os.environ['PATH']}"})
    return p.returncode, json.loads(p.stdout)


def test_haiku_takes_out_what_no_rule_can_see_and_reads_each_piece_once(ws):
    notes = ws / "BRIEF-notes.md"
    notes.write_text("The cap is live there and it LOSES there. Trend helps. H1-2026 +44.4%.\n")
    code, out = summarize(ws, json.dumps(["it LOSES there", "not in the text", ""]))
    assert code == 0 and out["notes_unread"] == 0 and "44.4" not in (ws.parent / "asked").read_text()
    result, _ = branch(ws)
    for text in (Path(result["prompt_file"]).read_text(), (Path(result["room"]) / "BRIEF-notes.md").read_text()):
        assert "LOSES" not in text and "Trend helps." in text
    assert summarize(ws, "[]")[1]["cost_usd"] == 0
    notes.write_text(notes.read_text() + "\nNew lesson.\n")
    assert summarize(ws, "[]")[1]["cost_usd"] == 0.01


def test_a_notes_answer_that_is_not_json_is_reported_and_asked_again(ws):
    code, out = summarize(ws, "sorry")
    assert code == 1 and out["notes_unread"] == 1 and out["errors"]
    assert "Trend helps." in Path(branch(ws)[0]["prompt_file"]).read_text()
    assert summarize(ws, "[]")[1]["notes_unread"] == 0


def test_only_recent_notes_are_shown(ws):
    (ws / "BRIEF-notes.md").write_text("".join(f"lesson {i} {'x' * 990}\n\n" for i in range(400)))
    text = (Path(branch(ws)[0]["room"]) / "BRIEF-notes.md").read_text()
    assert "lesson 399 " in text and "lesson 0 " not in text and 130_000 < len(text) <= 150_000


def test_the_room_has_the_code_and_no_prices_or_equity(ws):
    room = Path(branch(ws)[0]["room"])
    assert (room / "evolution_gen01-002.py").read_text() == "X = 2\n" and "X = 1" in (room / "evolution_gen01-001.py").read_text()
    assert "Z = 3" in (room / "shared/shared_mod.py").read_text() and "rule B" in (room / "ideas/gen01-002.txt").read_text()
    assert not (room / "equity").exists()


def test_the_room_follows_the_board(ws):
    room = Path(branch(ws)[0]["room"])
    (ws / "evolution_gen01-002.py").write_text("X = 22  # now H1-2026 +88.8%\n")
    (ws / "evolution_gen01-001.py").unlink()
    (ws / "evolution_gen01-009.py").write_text("X = 9\n")
    branch(ws, source="codex")
    assert "X = 22" in (room / "evolution_gen01-002.py").read_text() and "88.8" not in (room / "evolution_gen01-002.py").read_text()
    assert not (room / "evolution_gen01-001.py").exists() and (room / "evolution_gen01-009.py").exists()


def test_an_id_cannot_write_outside_the_room(ws):
    with (ws / "evolution.csv").open("a") as fh:
        fh.write("../../evil,,d,,pending,o,c,,,,\n")
    room = Path(branch(ws)[0]["room"])
    assert not list(room.parent.parent.rglob("evil.txt"))


def test_a_parent_file_that_the_brief_or_the_caller_names_is_in_the_room(ws):
    (ws.parent / "RULES.md").write_text("Cap 0.7. H1-2026 made +55.5%.\n")
    (ws.parent / "SECRET.md").write_text("55.5\n")
    (ws.parent / "CLAUDE.md").write_text("rules\n")
    room = Path(branch(ws, "--extra", "Follow ../RULES.md, see ../CLAUDE.md, not ../../etc/x.md or ../missing.md.")[0]["room"])
    text = (room / "shared/RULES.md").read_text()
    assert "Cap 0.7." in text and "55.5" not in text
    assert sorted(f.name for f in (room / "shared").glob("*.md")) == ["RULES.md"]


def test_a_board_with_its_own_launcher_gets_the_copy_beside_its_output(ws, monkeypatch):
    monkeypatch.delenv("EVOLVE_READ_ROOT")
    out, run = branch(ws)
    room = Path(out["room"])
    assert room == (run / "room").resolve() and str(room / "ideas") in Path(out["prompt_file"]).read_text()
    assert [b for b in BAD if b in everything_under(run)] == []


def test_refusals_on_the_holdout_are_hidden_even_when_a_launcher_dropped_its_columns():
    row = {"id": "g", "basedOnId": "", "description": "d", "performance": "0", "status": "complete",
           "rejection_reason": "Negative return in H1 2026 holdout: -88.8%"}
    assert "rejection_reason" not in clean_rows([row], H.for_board([row]))[0]


def test_every_source_is_sent_to_the_copy_and_opus_and_fable_keep_their_tools(ws, monkeypatch, tmp_path):
    out, _ = branch(ws)
    assert f"A copy of the board's files is in {out['room']}" in Path(out["prompt_file"]).read_text()
    assert not any("\ntools:" in (PLUGIN / f"agents/{name}.md").read_text() for name in ("ideator", "ideator-fable"))
    calls = {}

    def fake(cmd, **kw):
        calls[cmd[0]] = (cmd, kw.get("cwd"))
        return subprocess.CompletedProcess(cmd, 0, "k" if cmd[0] == "bash" else "", "")

    monkeypatch.setattr(ib.subprocess, "run", fake)
    monkeypatch.setattr(ib.shutil, "which", lambda name: name)
    (tmp_path / "p.txt").write_text("x")
    for source in ("codex", "neon", "grok"):
        try:
            ib.run_external(source, tmp_path / "p.txt", tmp_path, 5, tmp_path)
        except RuntimeError:
            pass  # the fakes answer nothing
    assert all(cwd == str(tmp_path) for name, (_, cwd) in calls.items() if name != "bash")
    assert "read-only" in calls["codex"][0] and calls["agy"][0].count("--add-dir") == 1 and str(ws) not in str(calls)


def test_a_launchers_own_filters_still_reach_the_model(ws, monkeypatch, tmp_path):
    """Launchers written for 0.3.18 replace these functions of ideate_branch and call the originals."""
    ctx = branch(ws)[1] / "ctx.json"
    seen, look, lines, ideas = [], ib.write_lookup, ib.history_lines, ib.load_ideas
    monkeypatch.setattr(ib, "load_ideas", lambda ws: [{k: v for k, v in i.items() if "2026" not in k} for i in ideas(ws)])
    monkeypatch.setattr(ib, "write_lookup", lambda ideas, folder: look([dict(i, description="own filter") for i in ideas], folder))
    monkeypatch.setattr(ib, "history_lines", lambda ideas, summaries, *a, **k: lines([dict(i, description="own line") for i in ideas], summaries, *a, **k))
    monkeypatch.setattr(ib, "run_external", lambda source, prompt, workdir, timeout, lookup=None: seen.append((prompt.read_text(), lookup)) or (0, "[]", ""))
    monkeypatch.setattr(ib.sys, "argv", ["x", "--working-dir", str(ws), "--context-file", str(ctx), "--out", str(tmp_path / "run/b.json"),
                                         "--source", "neon", "--strategy", "hill_climbing", "--ids", "gen09-001"])
    try:
        ib.main()
    except SystemExit:
        pass  # the fake answers no ideas
    (prompt, lookup), = seen
    assert "own line" in prompt and {f.read_text().split("\n")[3] for f in Path(lookup, "ideas").glob("*.txt")} == {"own filter"}


def test_a_launcher_without_a_main_guard_does_not_start_itself_again(ws, tmp_path):
    for i in range(120):  # enough new files for the worker processes
        (ws / f"evolution_gen50-{i:03d}.py").write_text("# 2026: +55.5%\nX = 1\n")
    run = branch(ws)[1]
    launcher = tmp_path / "launcher.py"
    launcher.write_text(f"""import multiprocessing, sys
multiprocessing.set_start_method("spawn")
sys.path.insert(0, {str(SCRIPTS)!r})
import ideate_branch as ib
print("started", file=sys.stderr)
ib.main()
""")
    out = tmp_path / "own/b.json"
    p = subprocess.run([sys.executable, str(launcher), "--working-dir", str(ws), "--context-file", str(run / "ctx.json"), "--out", str(out),
                        "--source", "codex", "--strategy", "hill_climbing", "--ids", "gen09-001", "--prompt-only"],
                       capture_output=True, text=True, timeout=50, env={**os.environ, "EVOLVE_READ_ROOT": str(tmp_path / "read")})
    assert p.returncode == 0, p.stderr
    assert p.stderr.count("started") == 1


def test_a_model_run_elsewhere_still_gets_the_copy(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(ib.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "k", ""))
    monkeypatch.setattr(ib.shutil, "which", lambda name: name)
    (tmp_path / "p.txt").write_text("x")
    for source in ("neon", "grok"):
        try:
            ib.run_external(source, tmp_path / "p.txt", tmp_path / "elsewhere", 5, tmp_path / "room")
        except RuntimeError:
            pass
    assert all(str(tmp_path / "room") in cmd for cmd in calls if cmd[0] in ("agy", "claude")) and {"agy", "claude"} <= {c[0] for c in calls}


def test_parallel_branches_share_one_copy_and_a_new_filter_rebuilds_it(ws):
    room = Path(branch(ws)[0]["room"])
    for i in range(130):  # enough to go to the process pool
        (ws / f"evolution_gen7-{i:03}.py").write_text(f"X = {i}  # H1-2026 lost -7.7%\n")
    run = ws.parent / "run-1"
    jobs = [subprocess.Popen([sys.executable, str(SCRIPTS / "ideate_branch.py"), "--working-dir", str(ws), "--context-file",
                              str(run / "ctx.json"), "--out", str(run / f"p{n}.json"), "--source", "opus", "--strategy",
                              "novel_exploration", "--ids", "gen02-007", "--prompt-only"], stdout=subprocess.DEVNULL) for n in range(3)]
    assert [job.wait() for job in jobs] == [0, 0, 0]
    copy = room / "evolution_gen7-129.py"
    assert "7.7" not in copy.read_text() and copy.read_text().startswith("X = 129  #")
    seen = json.loads((room / ".seen.json").read_text())
    for entry in seen.values():
        entry[-1] = "an older filter"
    (room / ".seen.json").write_text(json.dumps(seen))
    copy.write_text("what the older filter let through")
    branch(ws)
    assert copy.read_text().startswith("X = 129  #")
