# From the thesis to this project

[Back to the README](../README.md)

In 2021 I wrote my master's thesis on situational awareness for mobile robots. This project keeps the idea and replaces its
centre. All code and all figures are new.

## What stayed: the idea

A robot that only knows shapes sees a box and some free floor. A situation-aware robot also knows that the free floor is the
oncoming lane, and that a junction comes next. With that it can keep to traffic rules, break one on purpose when it has to,
and say why.

The main test in the thesis was to swap the travel direction in the map and leave the planner alone: the robot then drove on
the left. The third picture here is the same test. The second one is the step after it: now any rule can be changed like that.

![The same aisle three times. With the normal rulebook the robot borrows the other lane to pass a box. With travel direction as a hard rule it goes round through the next aisle. With left-hand traffic it does the mirror image.](rulebook.png)

## What I replaced: the way from situation to action

In the thesis I wrote that part by hand. True-or-false conditions described the situation, and for every combination that
mattered I wrote down a reaction. Overtaking, for example, was a sequence of phases, each with its own conditions and its own
driving command. The robot could always name the situation it was in. But there were two limits:

- **Every new situation needed a new entry.** In a situation I had not described, it did the wrong thing or got stuck.
- **Reactions got in each other's way.** With two obstacles I could still say which one counts. With more I could not.

Both come from the same choice: I had written down *what to do*. Now I write down *what must hold*, and a search finds what
to do.

```mermaid
flowchart LR
    A1["<b>2021</b><br/>Map with meaning"] --> B1["Conditions"] --> C1["A reaction for every<br/>situation, written by hand"] --> D1["Controller"]
    A2["<b>Here</b><br/>Map with meaning"] --> B2["Facts"] --> C2["Rules as<br/>constraints"] --> S2["Search"] --> D2["Controller"]
```

## Piece by piece

| In the thesis | Here |
|---|---|
| Lanes, with their direction and neighbours typed in | Roads are typed in; directions, junctions, crossings and blind corners are worked out from them |
| Conditions that are true or false | [Facts](../saplan/facts.py): the same idea |
| Three labels for the space around the robot: drivable, avoid, no-go | Four kinds of constraint: "no-go" became `forbid` and "avoid" became `cost`. `limit` used to belong to the lane, and `no_stop` is new |
| A reaction for every situation | Gone. The search does it |
| A traffic rule may be broken if there is a good reason | Such a rule has a price, and the order of the levels says which rule gives way first |
| It names the situation it is in | It plans again without a rule, to see whether that rule made a difference |
| A short look-ahead, and a longer one at junctions | It looks ahead to a place where stopping is allowed |
| The controller takes the first motion that does not collide | The controller solves one optimal control problem inside the reserved floor |

## What the thesis left open

- **People.** They were the reason for the thesis, but not part of it: it had boxes that stand still, and robots of its own
  kind. Here the robot shares the floor with simulated people and forklifts, and expects them to keep walking as they do now.
- **Many things at once.** The search does not care how many there are.
- **How far to look.** The thesis suggested that this should follow from the situation. Here it does, and
  [the measurement](results.md#how-far-to-look) is sobering: for one robot it makes hardly any difference. With several
  robots, a short fixed look-ahead ends in gridlock, and this one does not.
- **Urgent jobs.** They are the first line of the right of way.

## What is still open, or got lost

- The thesis had a car-like robot that needs room to turn. Here the search moves on a 1 m grid, and the controller drives a
  robot that can turn on the spot.
- All roads still run north-south or east-west.
- Both are simulations. Neither has shown that it works on a real robot.
