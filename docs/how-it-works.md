# How it works

[Back to the README](../README.md)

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

## Places have meaning

A scene file lists roads, walkways and stations. The rest is worked out from the geometry: which way a lane runs, where
junctions and crossings are, which aisles are one lane wide but used both ways, and where somebody could step out unseen.

The robot knows the building. It does not know what is lying around or who is walking there until it sees it.

## Rules are constraints

The engine knows four kinds of rules, and nothing about manoeuvres:

| Kind | Meaning |
|---|---|
| `forbid` | this step is not allowed |
| `no_stop` | passing is fine, but a plan must not end here |
| `limit` | a maximum speed |
| `cost` | allowed, at a price |

Four lines of the [rulebook](../saplan/rulebook.yaml), one of each kind:

```yaml
- {id: people_first,      forbid: true,  where: person_there,   why: "somebody will be there"}
- {id: keep_aisle_clear,  no_stop: true, where: in_single_lane, why: "no passing place in here"}
- {id: slow_near_people,  limit: 0.6,    where: person_close,   why: "slow near people"}
- {id: travel_direction,  cost: 4, level: efficiency, where: against_lane, why: "keep to your lane"}
```

`where` names a fact about the world, such as "somebody will be there". A fact is a few lines of Python in
[`facts.py`](../saplan/facts.py) and decides nothing. What follows from it is written in the
rulebook. The idea of describing a situation by such facts comes [from my thesis](from-thesis.md).

Costs live on levels that are compared in order, so no amount of saved time ever buys a drive across the walkway. If the
walkway is the only way through, the robot does use it, slowly.

Which of two robots goes first is a plain list of tie-breakers in the rulebook. It is data, but it is still a list
somebody wrote.

## The situation decides how far to look

Part of every plan is reserved, and the reserved part may only end where stopping is allowed. In an open lane that is
anywhere, so three seconds are enough. A one-lane aisle has no such place, so the robot looks to the far end before it enters.

![Three moments of one drive. Open lane: 3 seconds. Junction and crossing ahead: 7 seconds. One-lane aisle: 18 seconds.](look_ahead.png)

Whether this helps is another question. For a single robot it hardly does: see [the results](results.md#how-far-to-look).

## One stop is built in

Waiting, passing and going round come out of the search. One thing does not: if somebody steps onto the piece of floor the
robot is just driving onto, it stops where it is, in the middle of the step. The rules decide when that is the case, but the
stop itself is part of the simulator, and it takes no braking distance.

## It can say why

A rule matters right now if the plan would be different without it. That is tested by planning again without the rule,
twice a second. The label in the animation at the top of the README comes from this test, and so does the orange line in the
[playground](../web/).

## From cells to motion

The controller has no modes either. It solves one optimal control problem. The situation only changes its numbers: the floor
the robot owns at each moment, the speed limit there, and how long the problem is.

![Passing a box: the plan on the grid, the smooth path the controller drives, and its position and speed inside their limits.](control.png)

The controller runs after the simulation, along the plans the robot made. Nothing goes back from it to the search, and the
contacts in [the results](results.md) are counted on the plans, not on this smooth path.

## Where to look in the code

| File | What is in it |
|---|---|
| [`rulebook.yaml`](../saplan/rulebook.yaml) | the whole driving policy |
| [`world.py`](../saplan/world.py) | the semantic map, and what is derived from it |
| [`facts.py`](../saplan/facts.py) | the vocabulary the rules may use |
| [`rules.py`](../saplan/rules.py), [`search.py`](../saplan/search.py) | rules to constraints, constraints to plans |
| [`people.py`](../saplan/people.py) | people and forklifts, and the guess where they will be |
| [`mpc.py`](../saplan/mpc.py) | from cells to smooth motion |
| [`sim.py`](../saplan/sim.py), [`viz.py`](../saplan/viz.py) | everything around it |
| [`web/`](../web/) | the playground: the same planner in the browser |
| [`saplan/lab/`](../saplan/lab/), [`proposals/`](../proposals/) | the [rule lab](rule-lab.md), and changes to try in it |
| [`learn/`](../learn/) | the learned driver, and the comparison |

## What it stands on

- [Rulebooks](https://arxiv.org/abs/1902.09355) (Censi et al., 2019): rules with priorities.
- [Cooperative Pathfinding](https://cdn.aaai.org/ojs/18726/18726-52-22369-1-10-20210928.pdf) (Silver, 2005): search in space
  and time with reservations.
- [Semantic maps that configure constraint-based controllers](https://www.frontiersin.org/articles/10.3389/frobt.2023.917637)
  (Chen et al., 2023).
- [Spatio-temporal semantic corridors](https://arxiv.org/abs/1906.09788) (Ding et al., 2019).
- [SafetyNet](https://arxiv.org/abs/2109.13602) (Vitelli et al., 2021): a rule-based check behind a learned planner.
