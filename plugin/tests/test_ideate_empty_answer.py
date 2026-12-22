"""An external branch that answers `[]` found no ideas; it did not fail."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ideate_branch import parse_ideas

IDS = ["gen01-001"]
IDEA = '[{"id": "gen01-001", "basedOnId": "", "description": "buy low"}]'


@pytest.mark.parametrize("text", ["[]", "[ ]\n", "Nothing clears the bar.\n\n```json\n[]\n```\n"])
def test_closing_empty_array_is_no_ideas(text):
    assert parse_ideas(text, IDS) == []


def test_empty_array_earlier_in_the_transcript_is_noise():
    assert [i["id"] for i in parse_ideas("tags: []\n[]\n" + IDEA, IDS)] == IDS


@pytest.mark.parametrize("text", ["", "I could not finish.", "[]\nthen I crashed"])
def test_output_without_an_answer_still_fails(text):
    with pytest.raises(ValueError):
        parse_ideas(text, IDS)
