"""A small convolutional network: picture of the floor in, scores for the next move and its pace out."""
from __future__ import annotations

from pathlib import Path

import torch
from torch import nn

from .drivers import MOVES, PACES, Driver
from .observe import CHANNELS, Eyes, R

WEIGHTS = Path(__file__).with_name("weights.pt")


def look(inputs, outputs, stride=1):
    return nn.Sequential(nn.Conv2d(inputs, outputs, 3, stride, padding=1), nn.BatchNorm2d(outputs), nn.ReLU())


class Network(nn.Module):
    """Three looks at the same floor, each coarser and wider than the one before."""

    def __init__(self, width=32, hidden=192, without=()):
        super().__init__()
        self.shape = width, hidden, without                                    # `without`: channels it may not see
        self.blind = [CHANNELS.index(name) for name in without]
        self.fine = nn.Sequential(look(len(CHANNELS), width), look(width, width))                              # 1 m
        self.middle = nn.Sequential(look(width, 2 * width, 2), *(look(2 * width, 2 * width) for _ in "12"))    # 2 m
        self.coarse = nn.Sequential(look(2 * width, 4 * width, 2), look(4 * width, 4 * width))                 # 4 m
        n = [(size + 1) // 2 for size in (2 * R + 1, R + 1)]                   # cells per side of the two coarser maps
        self.near = slice(R - 2, R + 3), slice(n[0] // 2 - 2, n[0] // 2 + 3)   # keep the 5 x 5 cells around the robot
        numbers = 25 * width + 25 * 2 * width + n[1] ** 2 * 4 * width + 3
        self.head = nn.Sequential(nn.Linear(numbers, hidden), nn.ReLU(), nn.Dropout(.2),
                                  nn.Linear(hidden, len(MOVES) * (1 + len(PACES))))

    def forward(self, picture, goal):
        """(score per move, score per move and pace)"""
        if self.blind:
            picture = picture.index_fill(1, torch.tensor(self.blind, device=picture.device), 0)
        fine = self.fine(picture)
        middle = self.middle(fine)
        (a, b), whole = self.near, self.coarse(middle)
        out = self.head(torch.cat([fine[:, :, a, a].flatten(1), middle[:, :, b, b].flatten(1), whole.flatten(1), goal], 1))
        return out[:, :len(MOVES)], out[:, len(MOVES):].view(-1, len(MOVES), len(PACES))

    @torch.no_grad()
    def propose(self, sim, r):
        """All moves, best first, each at the pace the network likes best for it."""
        if getattr(self, "_for", None) is not sim:
            self._for, self._look = sim, Eyes(sim.world)
        pic, goal = self._look(sim, r)
        moves, paces = self(torch.from_numpy(pic)[None], torch.from_numpy(goal)[None])
        return [(m, PACES[paces[0, m].argmax()]) for m in moves[0].argsort(descending=True).tolist()]

    def save(self, path=WEIGHTS):
        half = {k: v.half().cpu() if v.is_floating_point() else v.cpu() for k, v in self.state_dict().items()}
        torch.save({"shape": self.shape, "weights": half}, path)

    @staticmethod
    def load(path=WEIGHTS):
        torch.set_num_threads(1)
        data = torch.load(path, weights_only=True)
        net = Network(*data["shape"])
        net.load_state_dict({k: v.float() if v.is_floating_point() else v for k, v in data["weights"].items()})
        return net.eval()


def driver(guarded=False, path=WEIGHTS) -> Driver:
    return Driver(Network.load(path).propose, guarded)
