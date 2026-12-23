# Situation-aware planning

[繁體中文](README.zh-TW.md)

**A simulated warehouse robot that overtakes, waits and takes detours. None of these manoeuvres is programmed: they come out of a search that has to obey a rulebook.**

*Situation-aware* means that it knows more than shapes: this free floor is the oncoming lane, those next metres are a crossing, and somebody is about to use it. What the robot may do follows from that.

![One robot in a warehouse it shares with people. A label next to it says which rule shapes its plan at that moment.](docs/hero.gif)

Here is one aisle, with a box in the way. In the [rulebook](saplan/rulebook.yaml), driving against the lane has a price, so the robot borrows the other lane for a moment. Turn the price into a ban, and the same search goes round:

![The same aisle three times. With the normal rulebook the robot borrows the other lane to pass a box. With travel direction as a hard rule it goes round through the next aisle. With left-hand traffic it does the mirror image.](docs/rulebook.png)

## Where the idea comes from

The third drive above repeats the main test of my 2021 master's thesis: swap the travel direction in the map, leave the planner alone, and the robot drives on the left. But what to do in each situation I still wrote by hand, and overtaking was a sequence of phases. In a situation I had not thought of, it could get stuck.

So here I no longer write down what to do. I write down what must hold, and the search finds what to do. [From the thesis to this project](docs/from-thesis.md)

## Try it yourself

[![The playground: the aisle with the box, the robot's plan in blue, and next to it the rulebook with a switch for every rule.](web/lane.png)](https://tsungyentsai.github.io/situation-aware-planning/web/#lane)

**[Open the playground](https://tsungyentsai.github.io/situation-aware-planning/web/#lane)**; it runs in your browser, on a phone too. "Blocked lane" is the aisle above: press "Forbid the other lane", and the robot goes round. Then put a box in the other aisle, too, and no allowed way is left. Or drop your own box, drag somebody into the way, switch a rule off. Open a rule that is lit, and an orange line shows what the robot would do without it.

## How it works

- **The map knows what places mean:** lanes, crossings, walkways, one-lane aisles, blind corners.
- **Rules are constraints.** The engine knows four kinds, and no manoeuvres.
- **A search** over place, heading and time finds the cheapest plan within the rules.
- **The look-ahead ends only where stopping is allowed.** So before a one-lane aisle, the robot looks to the far end.

One rule of each kind, shortened:

```yaml
- {id: travel_direction, cost: 4,       where: against_lane}
- {id: people_first,     forbid: true,  where: person_there}
- {id: keep_aisle_clear, no_stop: true, where: in_single_lane}
- {id: slow_near_people, limit: 0.6,    where: person_close}
```

[More on how it works](docs/how-it-works.md)

## Does it work?

In simulation, among 9 people, 2 forklifts, and things on the floor that the robot only knows once it sees them:

- **No contact while moving in 300 runs**, 20 hours of driving. But this robot stops at once, and a real one has to brake. By that measure it still [sees people too late](docs/rule-lab.md) two to three times an hour.
- **Without the rules about people**, it touched somebody in 18 of 32 runs. With them in none, for about one job in eight.
- **For a single robot, the varying look-ahead makes no real difference.** A fixed 3 seconds does as many jobs. With several robots, in scenes without people, 3 seconds end in gridlock. (6 runs each.)

[More results, and what they leave out](docs/results.md)

## Why not just learn it end to end?

I tried, on a small scale. A network learned to drive by watching the planner. In the building it was trained in, it does about as many jobs, and breaks a rule about once in 110 decisions. Then I changed one line of the rulebook:

![One line changed after training. The search goes round through the next aisle. The network alone drives past the box against the lane. The network with the rulebook as a guard breaks no rule, but circles in front of the box and never arrives.](learn/detour.png)

The network alone does not notice. With the rulebook as a guard over every step, it breaks no rule, but it circles in front of the box and does not arrive. **A guard can say no. It cannot say what to do instead.** That gap is where I would like to go next.

The network gets lanes and people as clean input, not pixels. [More on the comparison, and its limits](learn/README.md)

## What does a changed rule break?

"It crawls round every corner and there is hardly ever anybody there." So why not take the blind-corner rule out? The [rule lab](docs/rule-lab.md) drove both rulebooks through the same 260 random days of 4 minutes. Without the rule: 6 % more jobs, no contact. Rejected all the same, because people were seen too late to stop more than two and a half times as often.

It works the other way round, too. The lab's own numbers showed that the robot saw people too late, and often at crossings. One new line, slow down before every crossing, took away about a third of all these moments and cost 3 % of the jobs. It is in the rulebook now. [How that was decided](docs/rule-lab.md#the-sixth-line-from-a-gap-to-a-rule)

## What it is not

- **Not a real robot:** a 2D simulation, with perfect sensing inside the field of view.
- **Not real people:** the simulated ones stop for the robot or walk around it.
- **Not a proof:** towards people, safety is measured, not guaranteed.

## Let's discuss

1. What would a learned driver need to *plan* with a rule, not just be stopped by it?
2. If a robot can say *why*, who may change the *what*: the engineer, or the shift leader?
3. How far should a planner look when the people around it are the uncertain part?

## Run it

```bash
git clone https://github.com/TSUNGYENTSAI/situation-aware-planning
cd situation-aware-planning
pip install -e ".[dev]"

# half a minute among people, as an animation: out/run.gif
python -m saplan scenes/shared_warehouse.yaml --seed 19 --start 52 --seconds 82 --follow
# without the blind-corner rule, on 160 of the 260 days, as a report: out/full-speed-round-corners.html (a few minutes)
python -m saplan.lab proposals/full-speed-round-corners.yaml --days 160
# the tests
pytest
```

## Who made it

The idea comes from my master's thesis; the implementation is new. The direction is mine, and the code was written together with Claude. [Work it builds on](docs/how-it-works.md#what-it-stands-on)

MIT licence.
