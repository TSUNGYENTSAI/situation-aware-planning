"""The rule lab: same situation, two rulebooks, and a verdict that is not luck."""
import re

import pytest
import yaml

from saplan import facts
from saplan.lab import change, check, days, report, verdict
from saplan.lab.study import study
from saplan.rules import DEFAULT, Rulebook
from saplan.sim import Simulation
from saplan.world import load_scene

DETOUR, SHARED = "scenes/detour.yaml", "scenes/shared_warehouse.yaml"


def propose(tmp_path, **data):
    lines = [f"title: {data.pop('title', 'A change')}", "request: \"please\""]
    lines += ["rules:"] + [f"  - {r}" for r in data.pop("rules")] if "rules" in data else []
    path = tmp_path / "change.yaml"
    path.write_text("\n".join(lines) + "\n" + (yaml.safe_dump(data) if data else ""))
    return change.load(path)


NO_WRONG_SIDE = "{id: travel_direction, forbid: true, where: against_lane, why: \"keep to your lane\"}"


def test_a_change_touches_only_its_own_lines(tmp_path):
    c = propose(tmp_path, rules=["{id: walkway, cost: 2, level: courtesy, where: on_walkway, why: \"x\"}",
                                 "{id: extra, limit: 0.5, where: turns, why: \"y\"}"], remove=["blind_corner"], set={"patience": 3.0}, after="time")
    old, new = c.books()
    assert new.rules["walkway"]["cost"] == 2 and "blind_corner" not in new.rules and new["patience"] == 3.0
    assert list(new.rules)[-1] == "extra" and len(new.rules) == len(old.rules)
    assert sorted(sign for sign, _ in c.diff() if sign != " ") == sorted("-+-+-+")
    assert "# [s] waiting lifts a robot" in c.after and c.before == DEFAULT.read_text()


@pytest.mark.parametrize("name", ["keep-still-near-people", "walkway-price", "no-waiting-on-main-roads", "full-speed-round-corners"])
def test_the_fast_driver_drives_exactly_like_the_engine(name):
    book = change.load(f"proposals/{name}.yaml").books()[1]
    slow, fast = (Simulation(SHARED, book, 5, planner=p, explain=False).run(40) for p in (None, days.Driver(book)))
    assert slow == fast


def test_the_other_rulebook_can_take_over_in_the_middle(tmp_path):
    book = Rulebook()
    driver = days.Driver(book)
    sim = Simulation(SHARED, book, 2, planner=driver, explain=False)
    sim.run(20)
    twin = driver.take_over(sim)
    assert twin.run(20) == sim.run(20)[40:]                                     # same rulebook, same future, dice included
    assert twin.world.boxes is not sim.world.boxes


def test_two_equal_rulebooks_never_disagree():
    text = DEFAULT.read_text()
    driver = days.drivers(change.Change("same", "", text, text).books())
    a, b = (days.day(load_scene(SHARED), 3, 80, driver, side) for side in days.SIDES)
    assert a["asked"] > 50 and not a["differed"] and not a["moments"]
    assert {k: v for k, v in a.items() if k != "driving"} == {k: v for k, v in b.items() if k != "driving"}


def test_the_moment_is_found_where_the_box_is_and_names_the_rule(tmp_path):
    scene = load_scene(DETOUR)
    driver = days.drivers(propose(tmp_path, rules=[NO_WRONG_SIDE]).books(scene))
    found = days.day(scene, 0, 90, driver, "today")["moments"]
    assert found and found[0].change
    film = days.replay(scene, driver, found[0])
    start = film["today"]["robot"][0]
    assert start[:2] == film["proposed"]["robot"][0][:2]                                # one situation, two choices
    assert (8, 3) in [tuple(c) for plan in film["today"]["plan"] for c in plan[1:]]             # today: past the box, other lane
    assert not any((8, 3) in [tuple(c) for c in plan[1:]] for plan in film["proposed"]["plan"])
    assert "travel_direction" in film["proposed"]["why"][0]


def book_with(*rules):
    data = yaml.safe_load(DEFAULT.read_text())
    return {**data, "rules": data["rules"] + list(rules)}


@pytest.mark.parametrize("rule, complaint", [
    ({"where": "on_walkwya", "forbid": True}, "no fact called on_walkwya"),
    ({"where": "on_walkway", "no_stop": True}, "no_stop needs a fact about a place"),
    ({"where": "in_junction", "limit": .5}, "limit needs a fact about a step"),
    ({"where": "turns", "cost": 1, "level": "politeness"}, "no level called politeness"),
    ({"where": "turns"}, "does nothing"),
    ({"where": "turns", "id": "walkway", "limit": .5}, "used for two rules")])
def test_a_line_the_engine_would_silently_skip_is_reported(rule, complaint):
    assert check.wording(Rulebook().data) == []
    assert any(complaint in w for w in check.wording(book_with({"id": "new", "why": "", **rule})))


def test_two_rules_that_together_lock_a_station_are_both_named(monkeypatch):
    monkeypatch.setitem(facts.STATIC, "in_a", lambda w, me, s: any(w.has(c, "A") for c in s.cells[1:]))
    monkeypatch.setitem(facts.STATIC, "in_b", lambda w, me, s: any(w.has(c, "B") for c in s.cells[1:]))
    scene = dict(load_scene(DETOUR), zones=[{"id": "A", "kind": "x", "rect": [9, 2, 10, 3]}, {"id": "B", "kind": "x", "rect": [9, 6, 10, 7]}])
    a, b = ({"id": f"no_{k}", "forbid": True, "where": f"in_{k}", "why": ""} for k in "ab")
    assert check.unserved(Rulebook(book_with(a)), scene) == {} == check.unserved(Rulebook(book_with(b)), scene)
    lost = check.unserved(Rulebook(book_with(a, b)), scene)
    assert lost and all(set(rules) == {"no_a", "no_b"} for rules in lost.values())


def numbers(jobs, contacts=0):
    return {"hours": .1, "jobs": jobs, "contacts": contacts, "close": 100 - jobs}


def test_the_verdict_needs_more_than_a_lucky_day():
    limit = {"measure": "jobs", "worse_by": "5%", "say": ""}
    base = [numbers(80 + i % 5) for i in range(20)]
    clear = verdict.judge(verdict.Sample(base, [numbers(70 + i % 5) for i in range(20)]), limit)
    fine = verdict.judge(verdict.Sample(base, [numbers(80 + (i + 1) % 5) for i in range(20)]), limit)
    noisy = verdict.judge(verdict.Sample(base, [numbers(80 + i % 5 - (40 if i < 2 else 0)) for i in range(20)]), limit)
    assert (clear.status, fine.status, noisy.status) == ("broken", "met", "unsure")
    never = {"measure": "contacts", "never": True, "say": ""}
    once, often = (verdict.judge(verdict.Sample(base, base[n:] + [numbers(80, contacts=1)] * n), never) for n in (1, 6))
    assert once.status == "unsure" and "1 of 20" in once.note                   # one contact is no proof against the change, but no "never" either
    assert often.status == "broken"
    assert "none of 20 days" in verdict.judge(verdict.Sample(base, base), never).note
    assert verdict.decide([fine], None, True)[0] == "accept" and verdict.decide([fine, noisy], None, True)[0] == "not decided"
    assert verdict.decide([fine], None, False)[0] == "no effect" and verdict.decide([noisy, often], None, True)[0] == "reject"


def test_one_page_with_everything_in_it(tmp_path):
    wanted = {"days": {"scene": DETOUR, "seconds": 45, "number": 2, "examined": 2}, "sure": 95,
              "requirements": [{"measure": "jobs", "worse_by": "5%", "say": "Gets as much done"}, {"measure": "contacts", "never": True, "say": "Never touches"}]}
    result = study(propose(tmp_path, title="Never on the wrong <side>", rules=[NO_WRONG_SIDE], aim={"wrong_side": "less"}), wanted, workers=2)
    html = report.page(result)
    assert not re.search(r"(src|href)=\"(?!#)|https?://|@import|url\(", html)
    assert "&lt;side&gt;" in html and "{{" not in html and 'class="card moment"' in html
    assert "travel_direction" in html and report.text(result)


def test_a_rulebook_that_cannot_do_the_job_is_rejected_without_driving():
    wanted = {"days": {"scene": "scenes/fleet_storage.yaml", "seconds": 60, "number": 1, "examined": 1}}
    result = study(change.load("proposals/keep-out-of-narrow-aisles.yaml"), wanted)
    assert result["verdict"] == "reject" and "sample" not in result
    assert result["lost"] and all(rules == ["narrow_aisles_closed"] for rules in result["lost"].values())
    assert "narrow_aisles_closed" in report.page(result)


def test_the_example_proposals_are_written_correctly():
    from pathlib import Path
    files = [p for p in Path("proposals").glob("*.yaml") if p.name != "requirements.yaml"]
    assert len(files) >= 6
    for file in files:
        assert not check.wording(change.load(file).books(load_scene("scenes/shared_warehouse.yaml"))[1].data), file


def test_an_adopted_proposal_is_what_the_rulebook_says_and_can_still_be_judged():
    """The rulebook has the line by now. Against that the proposal would change nothing, and nobody could check the decision."""
    adopted = change.load("proposals/slow-onto-crossings.yaml")
    before, after = adopted.books()
    assert adopted.after == DEFAULT.read_text()
    assert "slow_onto_crossings" not in before.rules and [sign for sign, _ in adopted.diff() if sign != " "] == ["+"]
    assert {**before.rules, "slow_onto_crossings": after.rules["slow_onto_crossings"]} == after.rules
    driver, scene = days.drivers((before, after)), dict(load_scene(SHARED), walkers=0, forklifts=0, litter=None)
    assert days.day(scene, 0, 240, driver, "today")["differed"]                 # and the line does something


def test_a_change_can_be_judged_on_other_days():
    wanted = {"days": {"scene": DETOUR, "seconds": 45, "number": 1, "examined": 1}, "sure": 95, "requirements": []}
    result = study(change.load("proposals/walkway-price.yaml"), wanted, first=7, workers=1)
    assert [d["seed"] for d in result["sample"].today] == [7] and "numbers 7 to 7" in report.page(result)
