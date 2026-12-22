from saplan import mpc
from saplan.sim import Simulation


def test_motion_stays_in_the_reserved_corridor():
    for scene, seconds in (("scenes/detour.yaml", None), ("scenes/shared_warehouse.yaml", 60)):
        sim = Simulation(scene, explain=False)
        sim.run(seconds)
        poses, stats = mpc.track(sim.scene, sim.book["speed"], sim.log, "R1")
        assert stats["failed"] == 0 and stats["slack"] < 1e-3 and stats["solves"] > 20
        for x, y, _ in poses:
            assert (round(x), round(y)) in sim.world.places


def test_problem_length_follows_the_situation():
    sim = Simulation("scenes/fleet_storage.yaml", explain=False)
    sim.run(40)
    _, stats = mpc.track(sim.scene, sim.book["speed"], sim.log, "R1")
    lengths = {n for _, n in stats["length"]}
    assert min(lengths) <= 3 and max(lengths) >= 6
