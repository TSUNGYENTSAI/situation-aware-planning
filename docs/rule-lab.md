# The rule lab

**Change one line of the rulebook, and see what it does to behaviour before anybody accepts it.**

If behaviour is spread over branches in code, or over the weights of a network, nobody can say what a change will do.
Here it is a list of rules. So a wish from the warehouse floor can become one line, the line can be driven on many
random days, and somebody who does not program can read the result and decide.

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
happens on the floor, whether the line is accepted. (This is not built here.)

## Five examples

{{table}}

{{remarks}}

## How it decides

**Same days for both.** Each random day (4 minutes, 9 people on foot, 2 forklifts, things left on the floor) is driven once
under each rulebook, with the same people, errands and things.

**A yardstick outside the rulebook.** [`measure.py`](../saplan/lab/measure.py) looks only at where everybody was. The limits
are in [`requirements.yaml`](../proposals/requirements.yaml), and were fixed before the examples were run.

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
python -m saplan.lab check --take-out    # also: what breaks without it (some minutes)
```

The engine skips a rule whose fact is misspelled, without a word. The check does not. It also makes sure that every station
can still be served, and names the rules that together make one unreachable. Every proposal goes through these checks
before a single metre is driven.

{{check}}

## What it cannot do

- It can show that a change is bad, or that it does nothing. It cannot show that a change is safe on a real floor. The
  simulated robot stops at once, and the simulated people are polite.
- It only sees what is measured. {{lesson}}
- "Never" cannot be proven by driving. The report says what the days driven could have missed.
- Each requirement is judged on its own at 95 %, so with eight of them a false alarm now and then is to be expected.

## Where to look in the code

About {{lines}} lines in [`saplan/lab`](../saplan/lab): [`change.py`](../saplan/lab/change.py) patches the rulebook,
[`drive.py`](../saplan/lab/drive.py) lets a rulebook answer or take over in the middle of a run,
[`days.py`](../saplan/lab/days.py) drives the days and finds the moments, [`verdict.py`](../saplan/lab/verdict.py) decides,
[`check.py`](../saplan/lab/check.py) looks at the rulebook itself, and [`report.py`](../saplan/lab/report.py) draws the page.
