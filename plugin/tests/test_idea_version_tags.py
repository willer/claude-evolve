"""Each idea's `idea-LLM` tag names the exact model release that produced it.

A tag is only true if the source runs a pinned model, so every tag is checked against the
model ID its source really uses: the agent files' `model:` line, or the script's constants.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
import ideate_branch  # noqa: E402

HEADER = "id,basedOnId,description,performance,status,idea-LLM,run-LLM\n"


def agent_model(name):
    return re.search(r"^model: (\S+)$", (PLUGIN / "agents" / f"{name}.md").read_text(), re.M).group(1)


def test_tag_matches_the_pinned_model():
    models = {
        "opus": agent_model("ideator"),
        "fable": agent_model("ideator-fable"),
        "codex": ideate_branch.CODEX_MODEL,
        "neon": ideate_branch.NEON_MODEL,
        **ideate_branch.OPENROUTER_MODELS,
    }
    assert set(ideate_branch.IDEA_TAGS) == set(ideate_branch.SOURCES) == set(models)
    for source, model in models.items():
        family, version = ideate_branch.IDEA_TAGS[source].rsplit("-", 1)
        assert family in model
        assert re.search(rf"(?<!\d){re.escape(version)}(?!\d)", re.sub(r"(\d)-(\d)", r"\1.\2", model)), (source, model)


def test_skill_roll_is_the_agreed_split():
    skill = (PLUGIN / "skills/evolve-ideate/SKILL.md").read_text()
    arms = re.search(r"case \$r in (.*?) esac", skill).group(1)
    faces = {src: len(pat.split("|")) for pat, src in re.findall(r"([\d|]+|\*)\) src=(\w+);;", arms)}
    assert faces == {"opus": 2, "fable": 2, "codex": 2, "neon": 1, "grok": 1}
    assert set(faces) == set(ideate_branch.ENABLED_SOURCES)


def run(script, ws, *args):
    return subprocess.run([sys.executable, str(PLUGIN / "scripts" / script), "--working-dir", str(ws), *args],
                          capture_output=True, text=True)


def workspace(tmp_path):
    (tmp_path / "evolution.csv").write_text(HEADER)
    for name in ("algorithm.py", "evaluator.py", "BRIEF.md"):
        (tmp_path / name).write_text("")
    (tmp_path / "config.yaml").write_text('evolution_dir: "."\n')
    return tmp_path


def test_branch_result_carries_the_tag(tmp_path):
    ws = workspace(tmp_path)
    ctx = tmp_path / "ctx.json"
    ctx.write_text(json.dumps({"existing_descriptions": [], "top_performers": [], "brief": "b", "notes": ""}))
    p = run("ideate_branch.py", ws, "--context-file", str(ctx), "--out", str(tmp_path / "o.json"),
            "--source", "opus", "--strategy", "novel_exploration", "--ids", "gen01-001")
    assert p.returncode == 0, p.stderr
    assert json.loads((tmp_path / "o.json").read_text())["idea_llm"] == ideate_branch.IDEA_TAGS["opus"]


def test_append_ideas_refuses_an_untagged_idea(tmp_path):
    ws = workspace(tmp_path)
    idea = {"id": "gen01-001", "basedOnId": "", "description": "x"}
    p = run("evolve_csv.py", ws, "append-ideas", json.dumps([idea]))
    assert p.returncode != 0 and "idea-LLM" in p.stderr
    assert (ws / "evolution.csv").read_text() == HEADER
    p = run("evolve_csv.py", ws, "append-ideas", json.dumps([{**idea, "idea-LLM": "opus-5.6"}]))
    assert p.returncode == 0, p.stderr
    assert "opus-5.6" in (ws / "evolution.csv").read_text()
