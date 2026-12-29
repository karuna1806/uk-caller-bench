"""UK Caller Bench: when a British caller gives their details over the phone, does voice AI get
them right?"""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    top = argparse.ArgumentParser(prog="ukcb", description=__doc__)
    sub = top.add_subparsers(required=True, metavar="command")
    step_1(sub)
    step_2(sub)
    volunteers(sub)
    page(sub)
    args = vars(top.parse_args())
    args.pop("do")(**args)


def step_1(sub) -> None:
    from .fetch import ARCHIVES, WEIGHTS

    def fetch(names):
        from .fetch import fetch as one

        for name in ARCHIVES if names == ["all"] else names:
            one(name)

    p = sub.add_parser(
        "fetch",
        help="download recordings or a speech model",
        epilog=f"Recordings: {', '.join(ARCHIVES)}, or all of them with 'all'. "
        f"Models: {', '.join(WEIGHTS)}.",
    )
    p.add_argument("names", nargs="+", choices=[*ARCHIVES, *WEIGHTS, "all"], metavar="name")
    p.set_defaults(do=fetch)

    def hear(archives, **options):
        from .measure import hear as run

        run(archives=list(ARCHIVES) if archives == ["all"] else archives, **options)

    p = sub.add_parser("hear", help="run a speech model on clean and phone audio")
    p.add_argument("archives", nargs="+", choices=[*ARCHIVES, "all"], metavar="archive")
    p.add_argument("--run", required=True, help="name of the folder in runs/")
    p.add_argument("--model", dest="model_name", default="whisper-large-v3-turbo")
    p.add_argument("--device", help="mps, cuda or cpu, for Whisper. Picked for you if left out")
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--limit", type=int, help="only the first N clips")
    p.set_defaults(do=hear)

    def score(run):
        from .measure import score as go

        go(run)

    p = sub.add_parser("score", help="mark every detail in a run and print the table")
    p.add_argument("run")
    p.set_defaults(do=score)

    def compare(runs):
        from .measure import compare as go

        go(runs)

    p = sub.add_parser("compare", help="several speech models on the same recordings")
    p.add_argument("runs", nargs="+")
    p.set_defaults(do=compare)

    def review(runs, name):
        from .measure import review as go

        go(runs, name)

    p = sub.add_parser(
        "review", help="check the same-sound list without seeing which model wrote what"
    )
    p.add_argument("runs", nargs="+")
    p.add_argument("--name", help="your first name, to answer y or n for each pair")
    p.set_defaults(do=review)

    def seen(run):
        from .measure import seen_before

        seen_before(run)

    p = sub.add_parser("seen", help="has this model met the dataset before? (needs a Mac)")
    p.add_argument("run")
    p.set_defaults(do=seen)

    def export(archives, to):
        from .sheet import export as go

        go(list(ARCHIVES) if archives == ["all"] else archives, to)

    p = sub.add_parser("export", help="save the recordings for a model that runs somewhere else")
    p.add_argument("archives", nargs="+", choices=[*ARCHIVES, "all"], metavar="archive")
    p.add_argument(
        "--to", type=Path, required=True, help="a new folder for the sound and the sheet"
    )
    p.set_defaults(do=export)

    def mark(sheet, run, model):
        from .sheet import mark as go

        go(sheet, run, model)

    p = sub.add_parser("mark", help="mark the answers of a model that ran somewhere else")
    p.add_argument("sheet", type=Path, help="the answers.csv that export made, filled in")
    p.add_argument("--run", required=True, help="name of the folder in runs/")
    p.add_argument("--model", required=True, help="the model's name and version")
    p.set_defaults(do=mark)

    p = sub.add_parser("sample", help="save one clip as clean and phone audio, to listen to")
    p.add_argument("archive")
    p.add_argument("clip")
    p.set_defaults(do=sample)


def step_2(sub) -> None:
    def call(**options):
        from .agent.calls import run_calls

        run_calls(**options)

    p = sub.add_parser("call", help="run calls to the voice agent, with nobody at the keyboard")
    p.add_argument("--run", required=True, help="a name for this set of calls")
    p.add_argument("--version", default="all", help="which agent, for example v1-exact, or all")
    p.add_argument("--ears", dest="ears_name", default="whisper-large-v3-turbo",
                   help="a speech model. Or 'perfect' or 'one-wrong', which hand the agent text")  # fmt: skip
    p.add_argument("--brain", dest="brain_name", default="gemma4:12b",
                   help="a model in Ollama, or 'stand-in' for plain rules and no model")  # fmt: skip
    p.add_argument("--cards", default="1-50", help="for example 7, or 1-10")
    p.add_argument("--voices", choices=["computer", "people"], default="computer",
                   help="computer voices for a rehearsal, or the volunteers' recordings")  # fmt: skip
    p.add_argument("--live", action="store_true", help="through a real LiveKit room, in real time")
    p.set_defaults(do=call)

    def changes(run):
        from .agent.changes import report

        print(report(run))

    p = sub.add_parser("changes", help="before and after: what each version did on the same calls")
    p.add_argument("run")
    p.set_defaults(do=changes)

    def rules():
        from .agent.without import run

        run()

    p = sub.add_parser(
        "rules", help="take each rule away and see what it was holding up (a minute)"
    )
    p.set_defaults(do=rules)


def volunteers(sub) -> None:
    def people(action, what):
        from . import people

        if action == "add":
            print(f"added {people.add(Path(what))}")
        elif action == "forget":
            print(f"{what} is gone, along with {people.forget(what)} lines in the results")
        else:
            for p in people.listed():
                cards = ", ".join(map(str, p["cards"]))
                print(f"{p['code']:14} {p['grew_up']:18} {p['device']:22} cards {cards}")
            print(f"{len(people.listed())} people")

    p = sub.add_parser(
        "people", help="volunteers' recordings: list them, add a file, or forget one"
    )
    p.add_argument("action", nargs="?", choices=["list", "add", "forget"], default="list")
    p.add_argument("what", nargs="?", help="a file from the recording page, or a volunteer's code")
    p.set_defaults(do=people)


def page(sub) -> None:
    def site(url):
        from .site.build import build

        print(f"open {build(url) / 'index.html'}")

    p = sub.add_parser("site", help="build the public page from the run folders")
    p.add_argument("--url", default="", help="where the page will live, for the picture in links")
    p.set_defaults(do=site)


def sample(archive: str, clip: str) -> None:
    import soundfile as sf

    from .data import DATA, load_clips
    from .phone import CONDITIONS, MODEL_RATE

    chosen = next(c for c in load_clips(archive) if c.clip_id == clip)
    folder = DATA / "listen"
    folder.mkdir(parents=True, exist_ok=True)
    audio, rate = sf.read(chosen.path, dtype="float64")
    print(chosen.text)
    for condition, make in CONDITIONS.items():
        path = folder / f"{clip}-{condition}.wav"
        sf.write(path, make(audio, rate), MODEL_RATE)
        print(f"  {condition}: afplay {path}")


if __name__ == "__main__":
    main()
