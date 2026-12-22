"""Learns to do what the rules did in the collected data. Then drives itself, asks the rules again, learns again (DAgger).

    python -m learn.train                    everything: collect, train, one more round, writes learn/weights.pt
    python -m learn.train without_satnav     the same data, but the network does not see how far each cell is from the goal
"""
from __future__ import annotations

import sys
import time

import numpy as np
import torch
import torch.nn.functional as F

from .collect import DATA, collect
from .drivers import MOVES
from .model import WEIGHTS, Network
from .observe import CHANNELS, SCALE

RUNS, EPOCHS, BATCH = (600, 200), (10, 7), 512
MIRROR_MOVE = torch.tensor([MOVES.index({"left": "right", "right": "left", "slide left": "slide right",
                                         "slide right": "slide left"}.get(m, m)) for m in MOVES])
MIRROR_CHANNEL = torch.tensor([CHANNELS.index({"lane_left": "lane_right", "lane_right": "lane_left"}.get(c, c)) for c in CHANNELS])


def mirror(pic, goal, move):
    """Left and right swapped. Nothing in the rulebook prefers a side, only the lanes do, and they are in the picture."""
    pic = pic[:, MIRROR_CHANNEL.to(pic.device)].flip(3)
    pic[:, CHANNELS.index("speed_left")] *= -1
    return pic, goal * torch.tensor([1., -1, 1], device=goal.device), MIRROR_MOVE.to(move.device)[move]


def load(rounds):
    """Training set and a check set of whole runs that are never trained on."""
    parts = [np.load(DATA / f"round{i}.npz") for i in rounds]
    data = [torch.from_numpy(np.concatenate([p[k] for p in parts])) for k in ("pic", "goal", "move", "pace")]
    check = torch.from_numpy(np.concatenate([p["run"] % 12 == 11 for p in parts]))
    return [d[~check] for d in data], [d[check] for d in data]


def loss_of(net, pic, goal, move, pace):
    moves, paces = net(pic, goal)
    drives = move > 0
    return (F.cross_entropy(moves, move, label_smoothing=.02)
            + .3 * F.cross_entropy(paces[drives, move[drives]], pace[drives]), moves, paces)


def train(net, rounds, epochs, rate=2e-3):
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    data, check = load(rounds)
    net, n = net.to(device).train(), len(data[2])
    steps = epochs * (n // BATCH)
    opt = torch.optim.AdamW(net.parameters(), lr=rate, weight_decay=1e-2)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, rate, total_steps=steps, pct_start=.15)
    for epoch in range(epochs):
        order, total = torch.randperm(n), 0.0
        for i in range(n // BATCH):
            pic, goal, move, pace = (d[order[i * BATCH:(i + 1) * BATCH]].to(device) for d in data)
            pic, move, pace = pic.float() / SCALE, move.long(), pace.long()
            if i % 2:
                pic, goal, move = mirror(pic, goal, move)
            loss = loss_of(net, pic, goal, move, pace)[0]
            opt.zero_grad()
            loss.backward()
            opt.step()
            plan.step()
            total += loss.item()
        if epoch % 3 == 2 or epoch == epochs - 1:
            print(f"  epoch {epoch + 1:2d}  loss {total / (n // BATCH):.3f}  " + report(net, check, device), flush=True)
    return net


@torch.no_grad()
def report(net, check, device):
    """How often it agrees with the rules on runs it was not trained on, per move."""
    net.eval()
    right, pace_right, moves = [], [], check[2].long()
    for i in range(0, len(moves), 2048):
        pic, goal, move, pace = (d[i:i + 2048].to(device) for d in check)
        m, p = net(pic.float() / SCALE, goal)
        right.append((m.argmax(1) == move).cpu())
        pace_right.append((p[torch.arange(len(move)), move.long()].argmax(1) == pace)[move > 0].cpu())
    net.train()
    right = torch.cat(right).float()
    return (f"agrees {right.mean():.1%}, pace {torch.cat(pace_right).float().mean():.1%} | "
            + " ".join(f"{name} {right[moves == k].mean():.0%}" for k, name in enumerate(MOVES)))


def main():
    begin, net = time.time(), Network()
    print(f"{sum(p.numel() for p in net.parameters()):,} weights")
    for i, (runs, epochs) in enumerate(zip(RUNS, EPOCHS)):
        collect(i, runs)
        print(f"  collected, {time.time() - begin:.0f} s", flush=True)
        net = train(net, range(i + 1), epochs, 1e-3 if i else 2e-3)
        net.save(DATA / f"round{i}.pt")
        print(f"  trained, {time.time() - begin:.0f} s", flush=True)
    net.save(WEIGHTS)


def without_satnav():
    train(Network(without=("closer_to_goal",)), range(len(RUNS)), max(EPOCHS)).save(DATA / "without_satnav.pt")


if __name__ == "__main__":
    torch.manual_seed(0)
    without_satnav() if "without_satnav" in sys.argv else main()
