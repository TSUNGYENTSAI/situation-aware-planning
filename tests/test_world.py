from saplan.world import World, load_scene


def roads(**kw):
    return World({"name": "t", "size": [12, 12], "roads": [
        {"id": "A", "axis": "x", "at": 5, "span": [0, 11], "walkway": 1},
        {"id": "B", "axis": "y", "at": 5, "span": [0, 11], "lanes": 1}], **kw})


def test_lane_direction_follows_the_traffic_side():
    right, left = roads(), roads(traffic="left")
    assert right.places[1, 5].dirs == {"E"} and right.places[1, 6].dirs == {"W"}
    assert left.places[1, 5].dirs == {"W"} and left.places[1, 6].dirs == {"E"}


def test_junctions_crossings_and_one_lane_aisles_are_derived():
    w = roads()
    assert w.has((5, 5), "junction") and w.has((5, 6), "junction")
    assert w.has((5, 7), "crossing") and w.has((4, 7), "walkway")
    assert w.has((5, 2), "single_lane") and w.places[5, 2].dirs == {"N", "S"}


def test_racks_block_the_view():
    w = roads()
    assert w.sees((1, 5), (9, 5)) and not w.sees((1, 5), (5, 1))
    assert w.has((4, 5), "blind") and not w.has((1, 5), "blind")


def test_every_scene_loads():
    from pathlib import Path
    for path in Path("scenes").glob("*.yaml"):
        w = World(load_scene(path))
        for name, cell in w.stations.items():
            x, y = cell
            assert any((x + dx, y + dy) in w.places for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0))), (path, name)
