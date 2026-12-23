# The rule lab

**Change one line of the rulebook, and see what it does to behaviour before anybody accepts it.**

If behaviour is spread over branches in code, or over the weights of a network, a change is hard to put into words and
hard to review. Here behaviour is a list of rules. So a wish from the warehouse floor can become one line, the line can be
driven on many random days, and somebody who does not program can read the result and decide.

Driving old and new through the same scenes is ordinary regression testing. What the rulebook adds is that the change
itself can be read, and that every difference in behaviour comes with the rules that caused it.

```bash
python -m saplan.lab proposals/keep-still-near-people.yaml     # writes out/keep-still-near-people.html
```

![The top of a report: the request, the verdict, the changed line and the list of requirements.](rule-lab/report.png)

## A proposal

A proposal is a small file: what somebody asked for, the line it becomes, and what should get better.

```yaml
title: Stand still when somebody is near
request: "When someone walks close to it, it should just stand still until they are gone. Slow is not good enough."
rules:
  - {id: slow_near_people,  forbid: true,  where: person_close,           why: "stand still near people"}
aim: {close: less}
```

The line looks exactly as it would in [`rulebook.yaml`](../saplan/rulebook.yaml). A known id replaces that line, a new id
adds one; `remove:` and `set:` do the rest. The lab patches the text of the rulebook, so what is tested is the file you
would get.

A language model could write this file from the request. It would not have to be trusted: the lab decides, from what
happens on the simulated floor, whether the line is accepted. (This is not built here. A new fact is Python code, so
that part still needs somebody who reads code.)

## Six examples

Every verdict below comes out of the runs, not out of the plan. Those with numbers rest on 260 random days, 17 hours of
driving, under each of the two rulebooks (`--days 260`; six minutes on an idle laptop, twice that on a busy one). The first five
are judged against the rulebook as it is now. The sixth is a line that is in it by now, judged against the rulebook without it.

| What somebody asked for | The change | Verdict | Why |
|---|---|---|---|
| "It crawls round every corner and there is hardly ever anybody there." | remove `blind_corner` | **Reject** | 6 % more jobs, but people seen too late to stop go from 3.2 to 8.4 per hour |
| "It should just stand still until they are gone." | `slow_near_people`: `limit: 0.6` → `forbid: true` | **Reject** | hardly any driving close to people left, but 10 % fewer jobs, and it now stands in junctions and on crossings more than twice as long |
| "It keeps stopping on the main roads. Let it wait somewhere else." | new rule `no_stop` where `on_main_road`, and a [new fact](../proposals/new_facts.py) of 3 lines | **Accept** | 30 % less standing on main roads, and nothing on the list breaks |
| "I don't want to see it on the walkway. Make that cost a lot more." | `walkway`: `cost: 1` → `cost: 5` | **Changes nothing** | it never drove there to begin with: the price already ranks above any amount of saved time |
| "Nobody gets past it in the narrow aisles. Can it stay out?" | new rule `forbid` where `in_narrow_aisle`, new fact of 3 lines | **Reject**, before driving | stations S3 to S6 could not be served any more |
| "Five times an hour it comes upon somebody too late to stop. Can it be more careful before crossings?" | new rule `limit: 0.8` where `onto_a_crossing`, new fact of 3 lines | **Not decided**, then adopted by a person | a third fewer late sightings (4.3 → 2.9 per hour) for 3 % fewer jobs, but on one day it stood still for 62 s, and 60 is the limit |

Three reports to open: [full speed round corners](rule-lab/full-speed-round-corners.html),
[no waiting on the main roads](rule-lab/no-waiting-on-main-roads.html) and
[slow down before a crossing](rule-lab/slow-onto-crossings.html). GitHub shows them as text; download them first.

The first one is the reason to have a lab. More work done, and not one contact in 260 days: on those two numbers it would
have passed. What gives it away is how often somebody steps into view closer than a loaded robot needs to brake.

It also shows why "not decided" is a verdict. By default the lab drives 32 days, about a minute of computing. On those, people
seen too late went from 2.8 to 6.6 per hour, but that is 6 cases against 14, and the report says that about 130 days would settle
it. 260 did: 3.2 → 8.4 (the 32 days are part of the 260). The next three verdicts were the same after 32 days.

The first five examples are picked: about 25 changes were tried first, on other days than the ones reported, and these five
have something to show.

## The sixth line: from a gap to a rule

The sixth example came out of the lab itself, and it is in the rulebook now. This is how it got there.

1. **The lab showed the gap.** Nobody had asked. Its numbers said that the rulebook of that time, without any change, came upon
   somebody too late almost five times an hour. In 10 of the 13 cases on the first 60 days, `blind_corner` did not apply to the
   step it was on; in 7 of these it was driving onto a crossing at full speed.
2. **One line was proposed.** Slow down before every crossing, with the same 0.8 m/s as the corner rule. It was tried once, on 260
   days that nobody had looked at before (`--first-day 1000`).
3. **The verdict was "not decided".** The line does what it should: a third fewer late sightings, for 3 % fewer jobs. But on one
   day the robot stood still for 62 seconds. That is too long, and one day is too few to say whether the line is to blame.
4. **So that day was driven again.** A box had fallen on the only cell from which the station can be reached, and lay there for a
   minute. Then the world was copied, dice included, up to 20 seconds before the wait, and the old rulebook took over in the copy.
   It waited just as long. The box was the cause, not the line.
5. **A person said yes.** Whether fewer late sightings are worth 3 % fewer jobs is not a question for a program.

On 260 more days that nobody had looked at (`--first-day 2000`), the old rulebook against the new one:

| | without the line | with it |
|---|---|---|
| people seen too late to stop, per hour | 4.0 | 2.3 |
| jobs per hour | 85.3 | 83.1 |
| people waiting for the robot, minutes per hour | 0.68 | 0.85 |
| longest standstill | 60 s | 65 s, again behind a box in front of a station; in a copy of that day the old rulebook waits just as long |
| contacts | 0 | 0 |

**The gap is smaller, not closed.** The robot still sees somebody too late to stop two to three times an hour.

The [proposal](../proposals/slow-onto-crossings.yaml) now says `adopted: true`. With that, the lab compares the rulebook with
itself before that line, so the decision can still be checked. The [report](rule-lab/slow-onto-crossings.html) is the one the
decision was based on.

## How it decides

**Same days for both.** Each random day (4 minutes, 9 people on foot, 2 forklifts, things left on the floor) is driven once
under each rulebook, with the same people, errands and things to begin with.

**A yardstick outside the rulebook.** [`measure.py`](../saplan/lab/measure.py) looks only at where everybody was. The limits
are in [`requirements.yaml`](../proposals/requirements.yaml). They were set after the first trials and before the first of
the runs reported here, and have not been touched since.

**It says how sure it is.** The days are drawn again 4,000 times, with repetition. A requirement counts as kept or broken
only if at least 95 % of the draws agree. Otherwise the verdict is "not decided", with a guess at how many days would
settle it. A single contact is never waved through, and never blamed on the change without more evidence either.

**It finds the moments worth looking at.** Two runs drift apart after their first difference, so comparing them second by
second says nothing about a single decision. Instead:

1. Whoever drives, the *other* rulebook is asked at every decision what it would do in exactly this situation.
2. Where the two plans lead to different places, the whole world is copied, dice included, and the other rulebook takes
   over in the copy. Two half minutes follow that differ by one change of mind.
3. The moments are ranked by what came of them: contacts, waiting, metres lost, people held up. The report shows the best
   case against the change, the best case for it, and what usually happens, side by side, with the rules that shape the
   plan lit up while it plays.

![One moment, two futures: today's rulebook on the left, the proposed one on the right.](rule-lab/moment.png)

## Is the rulebook itself in order?

```bash
python -m saplan.lab check               # names, stations, how often each rule matters
python -m saplan.lab check --take-out    # also: what breaks without it (ten minutes; twice that on a busy laptop)
```

The engine skips a rule whose fact is misspelled, without a word. The check does not. It also makes sure that every station
can still be served, and names the rules that together make one unreachable. Every proposal goes through these checks
before a single metre is driven.

Today's rulebook passes: every name exists, and all 18 stations can be served. Then every rule is left out in turn: in 225
decisions sampled from 4 days, in one run with several robots, and on the same 32 days each.

| Without it | Rules |
|---|---|
| something on the list breaks | `blocked` (it runs into things), `people_first` (18 contacts instead of none), `slow_near_people` |
| days go differently, but 32 days do not show that anything on the list breaks | `private_station`, `give_way_crossing`, `walkway`, `blind_corner`, `slow_onto_crossings`, `zone_speed`, the four about where to stop, `travel_direction`, `lane_change`, `turning` |
| only robots among themselves notice | `reserved_space` |
| nothing changes at all | `right_of_way` |

The second row is not a list of rules to delete. The report writes "nothing on the list breaks" there, but it also says so when
32 days are too few to tell. We drove 260 days without three of these rules, and each time something got worse:

| Without it, on 260 days | | with it | without it |
|---|---|---|---|
| `blind_corner` | people seen too late to stop, per hour | 3.2 | 8.4 |
| `walkway` | minutes per hour that people wait for the robot | 0.9 | 2.0 |
| `slow_onto_crossings` | people seen too late to stop, per hour (days 2000 to 2259) | 2.3 | 4.0 |

Before the crossing rule was added, 32 days were enough to show it for the first two. That fits with the crossing rule slowing
the robot down in some of the same places, but we did not test the reason.

`right_of_way` is close to dead: in another sample of 687 decisions with several robots, taken with the rulebook before the
crossing rule, it changed one.

![The rulebook check: how many decisions each rule changes, and what breaks without it.](rule-lab/check.png)

## What it cannot do

- It can show that a change is bad, or that it does nothing. It cannot show that a change is safe on a real floor. The
  simulated robot stops at once, and the simulated people are polite.
- "Too late to stop" is a stand-in for danger: it assumes a robot that needs 0.5 s to react and brakes with 0.5 m/s². With
  a quicker robot the first example might pass.
- It only sees what is measured. If a kind of harm is not on the list of requirements, the lab will not object to it.
- "Never" cannot be proven by driving. The report says what the days driven could have missed.
- Each requirement is judged on its own at 95 %, so with eight of them a false alarm now and then is to be expected.

## Where to look in the code

About 1,400 lines in [`saplan/lab`](../saplan/lab): [`change.py`](../saplan/lab/change.py) patches the rulebook,
[`drive.py`](../saplan/lab/drive.py) lets a rulebook answer or take over in the middle of a run,
[`days.py`](../saplan/lab/days.py) drives the days and finds the moments, [`verdict.py`](../saplan/lab/verdict.py) decides,
[`check.py`](../saplan/lab/check.py) looks at the rulebook itself, and [`report.py`](../saplan/lab/report.py) draws the page.
