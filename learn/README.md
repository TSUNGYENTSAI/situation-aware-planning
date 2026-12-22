# A learned driver, judged by the same rulebook

**Why not just learn it end to end?** This folder tries it, on a small scale. A small network learns to drive by watching the rules drive. Then both do the same jobs, in the same warehouse, and the same [rulebook](../saplan/rulebook.yaml) judges every step.

The short answer: the network learns the job and most of the rules. But when somebody changes a rule afterwards, only a driver that still asks the rulebook follows.

![The same place three times, after travel direction was made a hard rule. The search goes round through the next aisle. The network alone drives past the box against the lane. The guarded network breaks no rule, but circles in front of the box and never arrives.](detour.png)

**A guard can say no. It cannot say what to do instead.** That is the most useful result on this page.

## Three drivers

| | Who picks the next step? | What does the rulebook do? |
|---|---|---|
| **rules** | the search in [`search.py`](../saplan/search.py) | sets the limits of the search |
| **network** | a small network, trained to copy the search | nothing; it only judges |
| **network + guard** | the same network, which ranks all its moves | the first move that breaks no `forbid`, slowed to every `limit`, and that still leads to a place where stopping is allowed |

The guard is about 45 lines ([`drivers.py`](drivers.py)). It names no situation and no manoeuvre; it asks the same `Constraints` as the search does.

**What the network sees** is a picture of 21 × 21 m around the robot, turned so that the robot looks up: lanes, crossings, walkways, one-lane aisles, stations, known things, and the people in view with their speed. It never gets a thing or a person that the robot has not seen, and there is a test for that. It gets the goal like a satnav would give it: how much closer to the goal each cell is over bare floor, without lanes, rules or obstacles.

**What it answers** is one of seven moves (stay, ahead, left, right, back, slide left, slide right) and one of three speeds. So it has to learn the speed rules too, and it can break them.

**How it learned:** 600 runs driven by the rules, in the known warehouse and in 450 random ones, then 200 runs in which the network drove and the rules said what they would have done (DAgger). About 139,000 decisions, 1.7 million weights, 17 minutes in all on a busy laptop.

## Same jobs, same dice

Seeds, one building and the size of the crowd were never seen in training. Every run is 4 minutes. The range in brackets is the 95 % range of the mean.

| | jobs done | compared with the rules, same seeds | steps against a rule | runs with a contact |
|---|---|---|---|---|
| **The building it was trained in** | | | | |
| rules | 5.1 | | 0 | 0 of 240 |
| network | 5.0 | −0.1 (−0.2 to +0.1) | 1.4 (1.0 to 1.7) | 3 of 240 |
| network + guard | 5.0 | −0.1 (−0.3 to +0.1) | 0 | 0 of 240 |
| **A building it has never seen** | | | | |
| rules | 4.7 | | 0 | 0 of 240 |
| network | 4.3 | −0.4 (−0.7 to −0.1) | 1.9 (1.6 to 2.3) | 4 of 240 |
| network + guard | 4.4 | −0.2 (−0.5 to 0.0) | 0 | 0 of 240 |
| **Twice the people** | | | | |
| rules | 4.2 | | 0 | 0 of 240 |
| network | 4.0 | −0.2 (−0.3 to −0.1) | 2.4 (2.0 to 2.8) | 1 of 240 |
| network + guard | 4.1 | −0.1 (−0.3 to 0.0) | 0 | 0 of 240 |

Jobs and steps: 40 runs per line. Contacts: 240 runs per line, because they are rare. A contact is touching a person, a forklift or a thing while moving, checked against where everything really was.

- **In the building it knows, the network is as good as its teacher.** In the new building it does 8 % fewer jobs, in the crowd 5 %.
- **It makes few mistakes, but it makes them everywhere.** One decision in 140 breaks a rule in the known building, one in 85 in the crowd. Only 11 of 40 runs in the known building were without a mistake. In 8 of 720 runs it drove into a box that it knew about. It never touched a person. The rules and the guarded network had no contact in 720 runs each; that difference is unlikely to be luck (p < 0.01).
- **The guard is cheap.** It overrules the network one to two times per run, and costs no jobs compared with the network alone.
- **The network does add something.** Without any learning, "drive towards the goal" with the same guard does 4.0 jobs in the known building, 1.1 fewer than the rules. Without the guard it touches somebody or something in 40 of 40 runs.

## A rule is changed after training

![Steps against the new line and jobs done, before and after three one-line changes, for the three drivers.](new_rule.png)

The grey bars are the same drivers under the old rulebook, counted against the new line. 40 runs per bar.

- **A new `forbid` or a new `limit`:** the guarded network follows from the first step, without training. Obeying the first one costs it half a job per run, the same as the rules. The network alone goes on as before. Of course it does: nobody told it.
- **A new price:** the guard does nothing. It only looks at what is not allowed, and a price allows everything. The search follows this change as well.
- **Obeying is not the same as knowing what to do.** In the warehouse, the guarded network keeps up with the rules because the clutter is gone after 30 to 80 seconds. In many of the runs we looked at, it just moves about in front of the box until then. If nobody takes the box away, it never arrives (picture at the top; we stopped after 2 minutes).

![Side by side: the same moment with the network alone and with the guard. Somebody stands in the lane. The network alone passes on the wrong side of the road; the guarded one backs up, waits and takes another way. Both arrive.](side_by_side.gif)

## Which rules did it pick up by itself?

Steps per run that break each rule, in the known building, 40 runs each. The first column is the driver that only wants to get closer to the goal and knows no rules.

| | no rules at all | network |
|---|---|---|
| slow at blind corners | 16.7 | 0.03 |
| the walkway is for people | 12.8 | 0.03 |
| slow near people | 10.8 | 0.8 |
| slow zone | 4.9 | 0.03 |
| somebody will be there | 4.6 | 0.4 |
| somebody is about to cross | 1.8 | 0.2 |
| something is lying there | 0.8 | 0.03 |

It picked up all of them to a large part. What depends only on the place is learned almost perfectly. What depends on where people will be a moment later is where most of the mistakes are left.

## What the numbers do not show

- **The network cannot win this comparison.** It copies the planner it is compared with, so "as good as the rules" is the most it can reach. On runs it was not trained on it agrees with its teacher in 92 % of the decisions. That says nothing about networks that learn from real driving.
- **"0 steps against a rule" is not a discovery.** The guard asks the same questions as the judge, so it has to be zero. What we measured is what the guard costs, and that the contacts disappear with it.
- **This is not end to end from pixels.** Lanes, crossings and people are handed to the network as such. Seeing them is a problem of its own, and here it is assumed away.
- **The satnav helps.** Trained with only the direction and distance to the goal, the network still does 4.7 jobs in the known building, but 3.8 instead of 4.3 in the new one.
- **DAgger made no difference that we could measure** (5.2 jobs and 1.2 wrong steps before, 5.0 and 1.4 after, 40 runs each). Plain copying was already enough here.
- **Everybody has the same protective stop.** The simulator makes any robot stand still when somebody steps onto the piece of floor it is entering. The plain network has it too.
- **One new building** was tested, drawn by hand. The people are simulated, and polite: they stop or walk around the robot.
- **Time:** one decision of the network takes 0.9 ms, with the guard 1.4 ms on average and 5 ms at worst (4 runs). The search takes 0.3 ms in most cases but up to 430 ms when the map has changed (120 ms if only the changed part is redone, as we do here). The search is plain Python and the network is not, so this is about steadiness, not about speed.

## Try it

```bash
pip install -e ".[dev,learn]"            # the second extra is PyTorch
pytest tests/test_learn.py               # uses the weights in this folder

python -m learn.figures detour           # the picture at the top, from scratch
python -m learn.evaluate table           # the stored results; `40` instead of `table` measures what is missing
python -m learn.train                    # collect and train again; 17 minutes here, on a laptop GPU
```

| File | What is in it |
|---|---|
| [`observe.py`](observe.py) | what the network sees |
| [`model.py`](model.py) | the network |
| [`drivers.py`](drivers.py) | from a proposal to a step; the guard |
| [`layouts.py`](layouts.py), [`collect.py`](collect.py), [`train.py`](train.py) | random warehouses, the teacher's decisions, learning |
| [`judge.py`](judge.py), [`evaluate.py`](evaluate.py) | judging any driver, and the comparison |
| [`figures.py`](figures.py) | the pictures on this page |

## What could come next

1. **Show the rulebook to the network.** Now it sees lanes; it could see what the rulebook says about them: which cells are forbidden, slow or expensive at this moment. A changed line would then change the picture, and the network could learn to go round instead of being told no.
2. **Let the guard hand over.** When it has said no a few times in a row, the search takes the wheel until the way is free.
3. **A better teacher than the rules.** A copy can hardly be better than what it copies. Learning from the outcome (jobs, time, near misses), with the guard in place, could be.
