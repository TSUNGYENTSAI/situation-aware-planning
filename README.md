# Situation-aware planning

[繁體中文](README.zh-TW.md)

**A warehouse robot that knows what places mean, drives by rules it can explain, and looks only as far ahead as the situation demands.**

![One robot in a warehouse it shares with people. A label next to it says which rule shapes its plan at that moment.](docs/hero.gif)

There is no "overtake", "give way" or "detour" in this code. The robot has a map that says what each piece of floor *means*, a [rulebook](saplan/rulebook.yaml) that says what may and may not happen there, and a search that finds the cheapest plan within those rules. Manoeuvres are what comes out.

So behaviour is changed by editing a line, not a branch:

![The same aisle three times. With the normal rulebook the robot borrows the other lane to pass a box. With travel direction as a hard rule it goes round through the next aisle. With left-hand traffic it does the mirror image.](docs/rulebook.png)

## Play with it

[![The playground: the warehouse with the robot's plan, and next to it the rulebook with a switch for every rule.](web/warehouse.png)](web/)

Clone the repository and open `web/index.html`. Nothing to install. Drop a box, drag somebody into the way, switch a rule off, or turn a price into a ban, and watch the plan change. Open a rule that is lit, and an orange line shows what the robot would do without it.

It is the same planner: [`web/check.html`](web/check.html) compares it with the Python one tick by tick, and counts contacts in 300 random runs while you watch.

## The idea

```mermaid
flowchart LR
    M["Semantic map<br/>lanes, crossings, walkways,<br/>one-lane aisles, blind corners"] --> F
    S["What it sees<br/>people, forklifts, things"] --> F["Facts<br/>somebody will be there,<br/>no passing place in here"]
    R["Rulebook<br/>forbid · no stop · limit · cost"] --> C["Constraints"]
    F --> C
    C --> P["Search<br/>cell × heading × time"]
    P --> K["Controller<br/>MPC inside the reserved floor"]
    P -. "which rules mattered?" .-> W["Why"]
```

**Places have meaning.** A scene file lists roads, walkways and stations. The rest is worked out from the geometry: which way a lane runs, where junctions and crossings are, which aisles are one lane wide but used both ways, and where somebody could step out unseen.

**Rules are constraints.** The engine knows four kinds, and nothing about manoeuvres:

```yaml
- {id: people_first,      forbid: true,  where: person_there,   why: "somebody will be there"}
- {id: keep_aisle_clear,  no_stop: true, where: in_single_lane, why: "no passing place in here"}
- {id: slow_near_people,  limit: 0.6,    where: person_close,   why: "slow near people"}
- {id: travel_direction,  cost: 4, level: efficiency, where: against_lane, why: "keep to your lane"}
```

Costs live on levels that are compared in order, so no amount of saved time ever buys a drive across the walkway. If the walkway is the only way through, the robot does use it, slowly.

**The situation decides how far to look.** Part of every plan is reserved, and it may only end where stopping is allowed. In an open lane that is anywhere, so three seconds are enough. A one-lane aisle has no such place, so the robot looks to the far end before it enters.

![Three moments of one drive. Open lane: 3 seconds. Junction and crossing ahead: 7 seconds. One-lane aisle: 18 seconds.](docs/look_ahead.png)

**It can say why.** A rule matters right now if the plan would be different without it. That is tested by planning again without the rule, twice a second. The label in the animation comes from this test.

**The controller has no modes either.** It solves one optimal control problem. The situation only changes its numbers: the floor the robot owns at each moment, the speed limit there, and how long the problem is.

![Passing a box: the plan on the grid, the smooth path the controller drives, and its position and speed inside their limits.](docs/control.png)

## Does it work?

In simulation, in this warehouse, with these simulated people: 9 on foot, 2 forklifts, and things dropped at random that the robot does not know about until it sees them.

![Contacts, jobs done and seconds blocking the way, with all rules and with groups of rules taken out.](docs/rules.png)

- With all rules, the robot never touched anybody while moving, in 32 runs of 5 minutes, and never came closer than 15 cm. Without the rules about people it touched somebody in 24 of the 32. Those rules cost about one job in nine.
- The same count over [300 runs in the browser](web/check.html), 20 hours of driving: no contact, closest 17 cm. A wide count is worth it. An earlier version looked just as good in 32 runs, and only 128 more showed that it brushed against somebody in 3 of them.
- The rules about where to stop make almost no difference to a robot on its own. They start to matter when robots meet:

![Jobs done, share of robots stuck and average look-ahead for fixed horizons and for the situation-dependent one, for 1, 5 and 10 robots.](docs/horizon.png)

- **One robot:** the horizon makes no real difference to the number of jobs. Looking further is just more work.
- **Several robots:** looking 3 seconds ahead ends in gridlock. Looking 20 seconds ahead works. Letting the situation decide works as well, with about half the look-ahead or less.

![Ten robots in one warehouse, all driving by the same rulebook.](docs/fleet.gif)

## Who may change a rule?

If behaviour is a list of rules, a wish from the warehouse floor can be one line, and one line can be tried before anybody accepts it. The [rule lab](docs/rule-lab.md) drives today's rulebook and the changed one through the same random days and writes a report that needs no programmer to read. It also finds the moments where the two would choose differently, and shows both futures side by side:

![One moment, two futures. Without the rule for blind corners the robot comes upon somebody too late to stop.](docs/rule-lab/moment.png)

| Somebody asks | The lab says |
|---|---|
| "It crawls round every corner and there is hardly ever anybody there." | **Reject.** 6 % more jobs, no contact, but people are seen too late to stop twice as often |
| "It keeps stopping on the main roads." | **Accept** a new `no_stop` line. 22 % less standing there, and no requirement is broken |
| "Can it be more careful before crossings?" | **Not decided.** A third fewer late sightings for 3 % fewer jobs, but one wait that was 2 s too long |

The last one came out of the lab itself. It had found a gap in this very rulebook: four to five times an hour the robot sees somebody too late to stop, and in about half of the cases looked at it was driving onto a crossing at full speed. The simulated robot stops at once, so nobody was touched. A real one cannot do that.

## Why not just learn it end to end?

Rules like these look modest next to end-to-end models. I think they are useful *because* a model may do the driving one day: a rulebook that can be read is also a teacher, a guard and a judge. [`learn/`](learn/) is a first, small try at that. A network learns to drive by watching the planner, and the same rulebook judges both.

![One line changed after training. The search goes round through the next aisle. The network alone drives past the box against the lane. The network with the rulebook as a guard breaks no rule, but circles in front of the box and never arrives.](learn/detour.png)

- In the building it was trained in, the network does as many jobs as the planner it copies. It breaks a rule about once in 140 decisions.
- Change one line of the rulebook afterwards, and the network does not notice. With the rulebook as a guard it obeys at once.
- But **a guard can say no; it cannot say what to do instead.** That gap, between obeying a rule and planning with it, is where I would like to go next.

The network sees lanes and people as clean input, not pixels, and it can hardly beat the planner it copies. What the numbers do not show is listed [there](learn/README.md#what-the-numbers-do-not-show).

## What it is not

- It is a 2D simulation with perfect sensing inside the field of view, on a 1 m grid. It has not driven a real robot.
- People are predicted to keep walking as they do now. They also mind the robot: they stop or walk around it. Real people are less predictable and less polite.
- Between robots, the plan on the grid cannot collide, because no two reserved pieces overlap. Towards people there is no such guarantee. That part is measured, not proven.
- The robot stops at once here. A real one needs room to brake, and by that measure it still meets people [too late](docs/rule-lab.md) four to five times an hour.
- Sometimes a person leaves the robot no choice but to stop where it should not, on average for about 12 seconds in 5 minutes.
- The order of who goes first is a plain list of tie-breakers in the rulebook. It is data, but it is still a list somebody wrote.

## Let's discuss

1. A guard can only say no. What should a learned driver be given so that it can *plan* with a rule instead: a picture of it, a price, the search itself?
2. If a robot can say *why*, who should be able to change the *what*: the engineer, or the shift leader?
3. How far should a planner look when the people around it are the uncertain part?

Open an issue if you have an opinion, a counterexample or a nastier warehouse.

## Try it

```bash
git clone https://github.com/TSUNGYENTSAI/situation-aware-planning
cd situation-aware-planning
pip install -e ".[dev]"

python -m saplan scenes/shared_warehouse.yaml --seed 19 --start 52 --seconds 82 --follow   # writes out/run.gif
python -m saplan scenes/fleet_warehouse.yaml --watch R9 --seconds 45
python -m saplan.lab proposals/full-speed-round-corners.yaml                               # writes out/full-speed-round-corners.html
pytest
```

Then change a line in [`rulebook.yaml`](saplan/rulebook.yaml) and run it again.

| File | What is in it |
|---|---|
| [`rulebook.yaml`](saplan/rulebook.yaml) | the whole driving policy |
| [`world.py`](saplan/world.py) | the semantic map, and what is derived from it |
| [`facts.py`](saplan/facts.py) | the vocabulary the rules may use |
| [`rules.py`](saplan/rules.py), [`search.py`](saplan/search.py) | rules to constraints, constraints to plans |
| [`people.py`](saplan/people.py) | people and forklifts, and the guess where they will be |
| [`mpc.py`](saplan/mpc.py) | from cells to smooth motion |
| [`sim.py`](saplan/sim.py), [`viz.py`](saplan/viz.py) | everything around it |
| [`web/`](web/) | the playground: the same planner in the browser |
| [`saplan/lab/`](saplan/lab/), [`proposals/`](proposals/) | the rule lab, and changes to try in it |
| [`learn/`](learn/) | the learned driver, and the comparison |

## Where it comes from

The idea goes back to my master's thesis on situational awareness for mobile robots (2021). This is a new implementation from scratch; only the concept is the same.

It stands on known work:
[Rulebooks](https://arxiv.org/abs/1902.09355) (Censi et al., 2019) for rules with priorities,
[Cooperative Pathfinding](https://cdn.aaai.org/ojs/18726/18726-52-22369-1-10-20210928.pdf) (Silver, 2005) for search in space and time with reservations,
[semantic maps that configure constraint-based controllers](https://www.frontiersin.org/articles/10.3389/frobt.2023.917637) (Chen et al., 2023),
[spatio-temporal semantic corridors](https://arxiv.org/abs/1906.09788) (Ding et al., 2019), and
[SafetyNet](https://arxiv.org/abs/2109.13602) (Vitelli et al., 2021) for a rule-based check behind a learned planner.

MIT licence.
