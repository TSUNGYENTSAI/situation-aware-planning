"""The playground must not drift from the rulebook, the scenes and the planner. If this fails: python web/make_data.py"""
import json
import re
import sys
from pathlib import Path

WEB = Path("web")
sys.path.insert(0, str(WEB))
import make_data  # noqa: E402


def stored(name):
    return json.loads((WEB / name).read_text().split(" = ", 1)[1].rstrip().rstrip(";"))


def test_rules_and_scenes_are_up_to_date():
    assert stored("data.js") == json.loads(json.dumps(make_data.data()))


def test_expected_drives_are_up_to_date():
    pairs = list(zip(make_data.cases(), stored("expected.js"), strict=True))
    for case, old in pairs[:3] + pairs[-2:]:       # the quick ones
        assert json.loads(json.dumps(make_data.drive(*case))) == old, case[0]


def test_the_page_works_from_a_file():
    for file in [*WEB.glob("*.js"), *WEB.glob("*.html"), *WEB.glob("*.css")]:
        code = file.read_text()
        assert not re.search(r"\bfetch\(|XMLHttpRequest|\bimport\b|type=.module|@import|(src|link[^>]*href)=.https?:|url\(.?https?:", code), file
