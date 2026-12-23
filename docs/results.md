# Results

[Back to the README](../README.md)

Everything here is simulation, in warehouses drawn by hand. The robot shares its warehouse with 9 simulated people on foot, 2
forklifts, and things dropped at random that it does not know about until it sees them.

## What the rules buy

![Contacts, jobs done and seconds blocking the way, with all rules and with groups of rules taken out.](rules.png)

- **With all rules** the robot never touched anybody while moving, in 32 runs of 5 minutes, and never came closer than 15 cm.
- **Without the rules about people** it touched somebody in 18 of the 32. Those rules cost about one job in eight.
- **The rules about where to stop** make almost no difference to a robot on its own. They start to matter when robots meet.

**A wide count is worth it.** An earlier version looked just as good in 32 runs, and only 128 more showed that it brushed
against somebody in 3 of them. So the same count can be run [in the browser](../web/check.html): 300 runs, 20 hours of
driving, no contact, closest 17 cm.

What "no contact" leaves out:

- Only contacts while the robot moves are counted. Standing still counts as safe.
- The robot stops at once when somebody steps in front of it. A real one needs room to brake. By that measure it still meets
  people too late; the [rule lab](rule-lab.md) counts how often.
- Contacts are counted on the plan the robot follows, not on the smooth path of the [controller](how-it-works.md#from-cells-to-motion).
- Sometimes a person leaves the robot no choice but to stop where it should not, on average for about 11 seconds in 5 minutes.

## How far to look

![Jobs done, share of robots stuck and average look-ahead for fixed horizons and for the situation-dependent one, for 1, 5 and 10 robots.](horizon.png)

- **One robot:** the horizon makes no real difference to the number of jobs. Looking further is just more work.
- **Several robots:** looking 3 seconds ahead ends in gridlock. Looking 20 seconds ahead works. Letting the situation decide
  works as well, with about half the look-ahead or less.

This rests on 6 runs per bar, and there are no people in the two scenes with several robots.

![Ten robots in one warehouse, all driving by the same rulebook.](fleet.gif)

## What it is not

- It is a 2D simulation with perfect sensing inside the field of view, on a 1 m grid. It has not driven a real robot.
- People are predicted to keep walking as they do now. They also mind the robot: they stop or walk around it. Real people are
  less predictable and less polite.
- Between robots, the plan on the grid cannot collide, because no two reserved pieces overlap. Towards people there is no such
  guarantee. That part is measured, not proven.

## Measure it again

```bash
python experiments.py rules      # writes docs/rules.json
python experiments.py horizon    # writes docs/horizon.json
python figures.py charts         # draws both charts from these files
```

The other comparisons have their own pages: [a change to the rulebook](rule-lab.md), and
[the learned driver](../learn/README.md).
