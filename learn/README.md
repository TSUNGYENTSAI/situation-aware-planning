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

**How it learned:** 600 runs driven by the rules, in the known warehouse and in 450 random ones, then 200 runs in which the network drove and the rules said what they would have done (DAgger). About 136,000 decisions, 1.7 million weights, 25 minutes in all on a busy laptop.

## Same jobs, same dice

Seeds, one building and the size of the crowd were never seen in training. Every run is 4 minutes. The range in brackets is the 95 % range of the mean.

| | jobs done | compared with the rules, same seeds | steps that break a rule | seconds stuck | seconds standing where it should not | runs with a contact |
|---|---|---|---|---|---|---|
| **The building it was trained in** | | | | | | |
| rules | 4.8 | | 0 | 4 (1 to 9) | 7 (5 to 8) | 0 of 240 |
| network | 4.8 | 0.0 (−0.1 to +0.1) | 1.7 (1.3 to 2.2) | 3 (0 to 8) | 7 (5 to 9) | 1 of 240 |
| network + guard | 4.8 | −0.1 (−0.3 to +0.1) | 0 | 4 (1 to 9) | 8 (6 to 11) | 0 of 240 |
| **A building it has never seen** | | | | | | |
| rules | 4.6 | | 0 | 11 (7 to 16) | 11 (8 to 15) | 0 of 240 |
| network | 4.2 | −0.4 (−0.8 to 0.0) | 1.9 (1.5 to 2.5) | 16 (11 to 23) | 16 (13 to 19) | 1 of 240 |
| network + guard | 4.2 | −0.5 (−0.8 to −0.1) | 0 | 16 (10 to 23) | 16 (13 to 19) | 0 of 240 |
| **Twice the people** | | | | | | |
| rules | 4.2 | | 0 | 5 (2 to 10) | 13 (12 to 15) | 0 of 240 |
| network | 4.0 | −0.1 (−0.3 to +0.1) | 3.2 (2.6 to 3.7) | 5 (2 to 10) | 16 (14 to 19) | 3 of 240 |
| network + guard | 3.9 | −0.2 (−0.4 to −0.1) | 0 | 6 (2 to 11) | 19 (16 to 22) | 0 of 240 |

Contacts rest on 240 runs per line, because they are rare; everything else rests on 40.

- *Steps that break a rule:* a `forbid`, or a `limit` it is too fast for, given what the robot knew when it started the step.
- *Seconds stuck:* no closer to the goal than before for more than 20 s, standing or driving in circles.
- *Seconds standing where it should not:* in a junction, on a crossing, in a one-lane aisle or facing traffic (`no_stop`).
- *Contact:* touching a person, a forklift or a thing while moving, checked against where everything really was.

What this says:

- **In the building it knows, the network is as good as its teacher.** In the new building it does 9 % fewer jobs. In the crowd it is 2 %, too little to be sure with 40 runs.
- **It makes few mistakes, but it makes them everywhere.** One decision in 110 breaks a rule in the known building, one in 60 in the crowd. Only 7 of 40 runs in the known building were without a mistake. In 5 of 720 runs it drove into a box, each time a box that the robot had already seen. It never touched a person. The rules and the guarded network had no contact in 720 runs each. Five seeds of 240 against none could still be luck (p = 0.06); with an earlier network and rulebook it was 7 against none.
- **It stops in the wrong places more often than the rules, and the guard does not cure that.** In the new building and in the crowd both learned drivers stand about 3 to 5 seconds longer per run where stopping is not allowed. The guard enforces `forbid` and `limit`. For `no_stop` it only checks that the robot can still get to a good place, not that it goes there.
- **The guard is cheap.** It overrules the network one to two and a half times per run, and we could not measure that it costs any jobs compared with the network alone.
- **The network does add something.** Without any learning, "drive towards the goal" with the same guard does 3.9 jobs in the known building, 0.9 fewer than the rules. Without the guard it touches somebody or something in 40 of 40 runs.

## A rule is changed after training

![Steps against the new line and jobs done, before and after three one-line changes, for the three drivers.](new_rule.png)

The grey bars are the same drivers under the old rulebook, counted against the new line. 40 runs per bar.

- **A new `forbid` or a new `limit`:** the guarded network follows from the first step, without training. Obeying the first one costs it about half a job per run, much the same as the rules. The network alone goes on as before. Of course it does: nobody told it.
- **A new price:** the guard does nothing. It only looks at what is not allowed, and a price allows everything. The search follows this change as well.
- **Obeying is not the same as knowing what to do.** In the warehouse, the guarded network keeps up with the rules because the clutter is gone after 30 to 80 seconds. In many of the runs we looked at, it just moves about in front of the box until then. If nobody takes the box away, it does not arrive: the picture at the top shows one minute, and after two minutes it was still there.

![Side by side: the same moment with the network alone and with the guard. A box lies in the lane. The network alone passes it on the wrong side of the road; the guarded one turns round and takes the next aisle. Both arrive.](side_by_side.gif)

## Which rules did it pick up by itself?

Steps per run that break each rule, in the known building, 40 runs each. The first column is the driver that only wants to get closer to the goal and knows no rules.

| | no rules at all | network |
|---|---|---|
| slow at blind corners | 16.7 | 0 |
| the walkway is for people | 12.8 | 0 |
| slow near people | 10.8 | 1.0 |
| slow before crossings | 8.2 | 0 |
| slow zone | 4.9 | 0 |
| somebody will be there | 4.6 | 0.6 |
| somebody is about to cross | 1.8 | 0.3 |
| something is lying there | 0.8 | 0 |

It picked up all of them to a large part. What depends only on the place it got right in all 40 runs. What depends on people, and on where they will be a moment later, is where the mistakes are left.

## What the numbers do not show

- **The network cannot win this comparison.** It copies the planner it is compared with, so "as good as the rules" is the most it can reach. On runs it was not trained on it agrees with its teacher in 91 % of the decisions. That says nothing about networks that learn from real driving.
- **"0 steps against a rule" is not a discovery.** The guard asks the same questions as the judge, so it has to be zero. (`no_stop` is not in that column; see above.) What we measured is what the guard costs, and that no contact was left with it.
- **This is not end to end from pixels.** Lanes, crossings and people are handed to the network as such. Seeing them is a problem of its own, and here it is assumed away.
- **The satnav helps.** Trained with only the direction and distance to the goal, the network does 4.2 jobs instead of 4.8 in the known building. In the new one it does 4.0 instead of 4.2, too little to be sure with 40 runs.
- **DAgger made no difference that we could measure** (4.8 jobs and 1.8 wrong steps before, 4.8 and 1.7 after, 40 runs each). Plain copying was already enough here.
- **Everybody has the same protective stop.** The simulator makes any robot stand still when somebody steps onto the piece of floor it is entering. In the known building it does so 7 times per run for the rules, 8 times for the network and 6 times for the guarded network. Without this stop the network still had no contact in 40 runs; an earlier network had one in 2 of 40.
- **One new building** was tested, drawn by hand. The people are simulated, and polite: they stop or walk around the robot.
- **Time** (4 runs, laptop on mains power): one decision of the network takes about 0.6 ms, with the guard 0.7 ms on average and 3 ms at worst. The search takes 0.1 ms in most cases, but 69 ms or more in one case out of twenty, when the map has changed. Redoing only the changed part of the map, as this folder does, brings that down to 10 ms. The search is plain Python and the network is not, so this is about steadiness, not about speed.

## Try it

```bash
pip install -e ".[dev,learn]"            # the second extra is PyTorch
pytest tests/test_learn.py               # uses the weights in this folder

python -m learn.figures detour           # the picture at the top, from scratch
python -m learn.evaluate table           # the stored results
python -m learn.train                    # collect and train again; 25 minutes here, on a laptop GPU
```

To measure again, delete `results.json` and run `python -m learn.evaluate 40` and `python -m learn.evaluate audit 200`. Two of the controls (before DAgger, without satnav) need weights that are not in the repository. `python -m learn.train` and then `python -m learn.train without_satnav` make them; without them, these controls are skipped.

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
