"""Ideators see every old idea the source's window can hold, and lose detail before they lose ideas."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ideate_branch as ib  # noqa: E402


def ideas(n, length):
    return [f"idea-{i:05d} ".ljust(length, "x") for i in range(n)]


def shown(text):
    return [line for line in text.splitlines() if line.startswith("idea-")]


def test_everything_goes_in_whole_when_it_fits():
    old = ideas(50, 3_000)
    assert ib._clip_descriptions(old, 200_000) == "\n".join(old)


def test_ideas_are_shortened_before_any_is_dropped():
    out = ib._clip_descriptions(ideas(1_000, 1_000), 500_000)
    lines = shown(out)
    assert len(lines) == 1_000 and lines[0].startswith("idea-00000")
    assert {len(line) for line in lines} == {499}  # the longest cut that fits: 1000 * (499 + newline)
    assert out.startswith("(descriptions cut at 499 characters)")


def test_short_ideas_keep_their_full_text_when_long_ones_are_cut():
    out = shown(ib._clip_descriptions(ideas(10, 200) + ideas(10, 5_000), 20_000))
    assert [len(line) for line in out[:10]] == [200] * 10
    assert {len(line) for line in out[10:]} == {1_798}


def test_the_oldest_go_only_when_the_shortest_cut_is_too_long():
    n = 10_000
    out = ib._clip_descriptions(ideas(n, 1_000), 161 * 9_000)
    lines = shown(out)
    assert len(lines) == 9_000 and {len(line) for line in lines} == {ib.DESC_MIN_CLIP}
    assert lines[0].startswith("idea-01000") and lines[-1].startswith("idea-09999")
    assert "oldest 1000 of 10000 descriptions omitted" in out.splitlines()[0]


def test_a_description_is_one_line_and_an_empty_board_is_fine():
    assert ib._clip_descriptions(["a\nb\r\n c", None], 100) == "a b c\n"
    assert ib._clip_descriptions([], 100) == ""


@pytest.mark.parametrize("source", ib.SOURCES)
def test_each_source_gets_its_own_budget(source):
    ctx = {"existing_descriptions": ideas(20_000, 2_000), "top_performers": [], "brief": "b",
           "notes": "n" * 2_000_000}
    prompt = ib.build_prompt(ctx, "hill_climbing", ["gen02-001"], None, {}, "", source)
    room = ib.DESC_BUDGET[source] + ib.NOTES_BUDGET[source]
    assert room - 5_000 < len(prompt) < room + 5_000


def test_every_source_has_a_budget_no_smaller_than_the_old_shared_one():
    assert set(ib.DESC_BUDGET) == set(ib.NOTES_BUDGET) == set(ib.SOURCES)
    assert min(ib.DESC_BUDGET.values()) >= 260_000 and min(ib.NOTES_BUDGET.values()) >= 40_000


def test_a_long_prompt_is_split_into_whole_reads(tmp_path):
    prompt = "\n".join(ideas(500, 900)) + "\nlast line"
    launch = ib.write_parts(prompt, tmp_path / "b.json.prompt.txt")
    files = [Path(line) for line in launch.splitlines() if line.startswith("/")]
    texts = [f.read_text() for f in files]
    assert len(files) == 11 and "".join(texts) == prompt  # nothing lost, nothing repeated, in order
    assert all(len(t) <= ib.READ_PART and t.endswith("\n") for t in texts[:-1])
    assert files == sorted(files)
    # An older skill sends the subagent to the prompt file itself: it must lead to the same parts.
    assert (tmp_path / "b.json.prompt.txt").read_text() == launch + "\n"
    assert (tmp_path / "b.json.prompt.full.txt").read_text() == prompt


def test_the_history_comes_after_everything_else_a_branch_needs():
    ctx = {"existing_descriptions": ["OLD"], "top_performers": [{"id": "gen01-001", "performance": 1.0, "description": "TOP"}],
           "brief": "THE-BRIEF", "notes": "THE-NOTES"}
    prompt = ib.build_prompt(ctx, "hill_climbing", ["gen02-001"], None, {}, "THE-EXTRA")
    order = [prompt.index(x) for x in ("THE-EXTRA", "TOP", "THE-BRIEF", "THE-NOTES", "OLD", ib.RETURN_FORMAT)]
    assert order == sorted(order) and prompt.endswith("\n")


def test_a_short_prompt_is_one_file(tmp_path):
    launch = ib.write_parts("short", tmp_path / "b.json.prompt.txt")
    assert "one prompt" not in launch and launch.count(str(tmp_path)) == 1


def test_a_line_longer_than_a_part_is_still_all_there():
    assert ib.split_for_read("x" * 25 + "\nend", 10) == ["x" * 10, "x" * 10, "x" * 5 + "\nend"]
