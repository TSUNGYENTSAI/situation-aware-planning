# Playground

![The lane is blocked. Blue: what the robot will do. Orange: what it would do without the rule that is open.](lane.png)

[Play it here](https://tsungyentsai.github.io/situation-aware-planning/web/), or open `index.html`. There is nothing to install or build, and it asks the network for nothing.

- Click the floor to drop or remove a box, drag a person into the robot's way, click a station to send the robot there.
- Switch a rule off, forbid it, or change its price or limit. The changed line is shown as it would stand in the YAML file, and
  the address of the page then holds your rulebook, so you can send it to somebody.
- Open a rule that is lit: the orange line is what the robot would do right now without it. If only the timing would change, it
  says by how much.

`world.js`, `rules.js`, `search.js`, `people.js` and `sim.js` are a port of the files of the same name in `saplan/`, for one
robot. `check.html` drives ten fixed cases and compares every tick with what Python did, down to the number of places
searched; its button counts how often the robot touches anybody in 300 random runs. `view.js` draws, `app.js` is the page.

Rules and scenes are not copied by hand. After changing a rule, a scene, `situations.yaml` or the planner, run

    python web/make_data.py

Only in the playground: people who walk a given path, people you can drag, and a robot that visits stations for ever. The dice
differ from Python's, so the same seed gives other people here.
