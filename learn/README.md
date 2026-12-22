# A learned driver, judged by the same rulebook

**Why not just learn it end to end?** This folder tries it, on a small scale. A small network learns to drive by watching the rules drive. Then both do the same jobs, in the same warehouse, and the same [rulebook](../saplan/rulebook.yaml) judges every step.

The short answer: the network learns the job and most of the rules. But when somebody changes a rule afterwards, only a driver that still asks the rulebook follows.

![The same place three times, after travel direction was made a hard rule. The search goes round through the next aisle. The network alone drives past the box against the lane. The guarded network breaks no rule, but circles in front of the box and never arrives.](detour.png)

**A guard can say no. It cannot say what to do instead.** That is the most useful thing we learned here.

## Three drivers

| | Who picks the next step? | What does the rulebook do? |
|---|---|---|
| **rules** | the search in [`search.py`](../saplan/search.py) | sets the limits of the search |
| **network** | a small network, trained to copy the search | nothing; it only judges |
| **network + guard** | the same network, which ranks all its moves | the first move that breaks no `forbid`, slowed to every `limit`, and that still leads to a place where stopping is allowed |

The guard is about 30 lines ([`drivers.py`](drivers.py)). It names no situation and no manoeuvre; it asks the same `Constraints` as the search does.

**What the network sees** is a picture of 21 × 21 m around the robot, turned so that the robot looks up: lanes, crossings, walkways, one-lane aisles, stations, known things, and the people in view with their speed. It never gets a thing or a person that the robot has not seen, and there is a test for that. It gets the goal like a satnav would give it: how much closer to the goal each cell is over bare floor, without lanes, rules or obstacles.

**What it answers** is one of seven moves (stay, ahead, left, right, back, slide left, slide right) and one of three speeds. So it has to learn the speed rules too, and it can break them.

**How it learned:** 600 runs driven by the rules, in the known warehouse and in 450 random ones, then 200 runs in which the network drove and the rules said what they would have done (DAgger). About 139,000 decisions, 1.7 million weights, 17 minutes on a busy laptop.

## Same jobs, same dice

@@MAIN@@

## A rule is changed after training

![Steps against the new line and jobs done, before and after three one-line changes, for the three drivers.](new_rule.png)

@@CHANGE@@

![Side by side: the same moment with the network alone and with the guard. Somebody stands in the lane. The network alone passes on the wrong side of the road; the guarded one backs up, waits and takes another way. Both arrive.](side_by_side.gif)

## Which rules did it pick up by itself?

@@PICKUP@@

## What the numbers do not show

@@LIMITS@@

## Try it

```bash
pip install -e ".[dev,learn]"            # the second extra is PyTorch
pytest tests/test_learn.py               # uses the weights in this folder

python -m learn.figures detour           # the picture at the top, from scratch
python -m learn.evaluate table           # the stored results; `40` instead of `table` measures what is missing
python -m learn.train                    # collect and train again, about 15 minutes, no GPU farm needed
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
