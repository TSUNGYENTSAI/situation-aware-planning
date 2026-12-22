"""python -m saplan.lab proposals/walkway-price.yaml     try a change to the rulebook on random days, write a report
python -m saplan.lab check                            is the rulebook in order, and which rules shape what the robot does?
python -m saplan.lab check --take-out                 the same, and what breaks when each rule is left out (about ten minutes)"""
import argparse
from pathlib import Path

import yaml

from ..rules import DEFAULT
from . import change, report
from .study import study, survey


def main():
    ask = argparse.ArgumentParser(prog="python -m saplan.lab", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("proposal", help="a YAML file with the change, or the word check")
    ask.add_argument("-o", "--out", help="where to write the page (default: out/<name>.html)")
    ask.add_argument("--days", type=int, help="how many random days (default: what the requirements file says)")
    ask.add_argument("--first-day", type=int, default=0, help="start at another day: judge a change on days it was not made from")
    ask.add_argument("--take-out", action="store_true", help="with check: leave out each rule in turn")
    ask.add_argument("--requirements", default="proposals/requirements.yaml")
    args = ask.parse_args()
    wanted, path = yaml.safe_load(Path(args.requirements).read_text()), Path(args.proposal)
    if args.proposal == "check":
        text = DEFAULT.read_text()
        result = survey(change.Change("The rulebook", "", text, text), wanted, args.take_out, args.days)
        page, words = report.rulebook_page(result), report.rulebook_text(result)
    else:
        result = study(change.load(path), wanted, args.days, first=args.first_day)
        page, words = report.page(result), report.text(result)
    out = Path(args.out or f"out/{path.stem}.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)
    print(f"{words}\n\n{out}  ({result['seconds']:.0f} s)")


if __name__ == "__main__":
    main()
