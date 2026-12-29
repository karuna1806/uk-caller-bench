"""Run calls with nobody at the keyboard, and write down one outcome for each.

Quick calls skip the waiting: each clip goes straight to the speech model and each reply goes
straight back to the caller. The agent, its tools, the diary and the judge are exactly the ones
a live call uses. What a quick call cannot show is turn-taking and delay. `live.py` does that.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from livekit.agents import AgentSession, APIConnectOptions
from livekit.agents.voice.agent_session import SessionConnectOptions

from ..data import DATA
from ..hear import MODELS, ollama_version
from ..phone import phone
from ..runs import RUNS, about_this_machine, read_json, read_lines, write_json, write_lines
from .caller import Caller
from .cards import Card, load_cards, misheard, script
from .desk import BOOKED, GREETING, VERSIONS, Desk, Log, Version
from .diary import Diary
from .judge import OUTCOMES, TITLES, claimed_early, judge
from .receptionist import BRAIN, STAND_IN, STEPS, Receptionist, brain
from .voices import callers

# Not speech models. They hand the agent text, so we decide exactly what it gets wrong.
TEXT = {
    "perfect": lambda card: card,  # every word is right
    "one-wrong": misheard,  # in every call, one detail is always written down as the twin's
}
MAX_TURNS = 14
TRIES = 3
# A language model on a laptop can be slow to answer. That is a delay to report, not an error.
WAIT = SessionConnectOptions(llm_conn_options=APIConnectOptions(timeout=90))
CALLS = RUNS / "calls"
REHEARSALS = DATA / "rehearsals" / "calls"


@dataclass
class Call:
    card: Card
    desk: Desk
    voice: str
    said: list[str] = field(default_factory=list)  # by the agent, apart from the fixed sentences
    gaps: list[float] = field(default_factory=list)  # live calls only, in seconds
    seconds: float = 0.0

    def result(self) -> dict:
        diary, wanted = self.desk.diary, self.card
        target = (diary.person_id(wanted.person), diary.slot_id(wanted.slot))
        booked = [tuple(b) for b in diary.bookings(self.desk.call_id)]
        people = {p["id"]: f"{p['first_name']} {p['last_name']}" for p in diary.people()}
        twin = diary.person_id(wanted.twin)
        return {
            "card": wanted.number,
            "kind": wanted.kind,
            "caller": wanted.person.name,
            "voice": self.voice,
            "outcome": judge(target, booked, self.desk.result == BOOKED),
            "booked": [
                {
                    "person": people[p],
                    "who": "caller" if p == target[0] else "twin" if p == twin else "someone else",
                    "slot": f"{diary.slot_time(s):%Y-%m-%d %H:%M}",
                    "slot_right": s == target[1],
                }
                for p, s in booked
            ],
            "told": self.desk.result,
            "claimed_early": claimed_early(self.said),
            "turns": self.desk.turns,
            "seconds": round(self.seconds, 1),
            **({"reply_gaps": [round(g, 2) for g in self.gaps]} if self.gaps else {}),
        }


def new_call(
    card: Card, version: str | Version, voice: str, deck=None, clock=time.perf_counter
) -> Call:
    """Every call gets its own fresh diary, so no call can change the next."""
    diary = Diary(deck or load_cards())
    version = VERSIONS[version] if isinstance(version, str) else version
    return Call(card, Desk(diary, version, f"card-{card.number}", Log(clock)), voice)


async def quick_call(
    card: Card, version, voice, ears, llm=None, deck=None, listens: bool = True
) -> Call:
    """`ears` is a speech model, or a function that says what was written down for this caller."""
    ears = TEXT[ears] if isinstance(ears, str) else ears
    call = new_call(card, version, voice.name, deck)
    desk, caller = call.desk, Caller(card, listens=listens)
    started = time.perf_counter()
    llm = llm or brain()
    async with AgentSession(
        llm=llm,
        vad=None,
        turn_handling={"turn_detection": None},
        max_tool_steps=STEPS,
        conn_options=WAIT,
    ) as session:
        await session.start(Receptionist(desk))
        reply = GREETING
        desk.log.add("said", reply)
        for _ in range(MAX_TURNS):
            clips = caller.answer(reply)
            if not clips:
                break
            sound, rate, words = await asyncio.to_thread(voice.say, card, clips)
            desk.log.add("spoke", words)
            if callable(ears):
                lines = script(ears(card))
                heard = " ".join(lines[c] for c in clips)
            else:
                heard = (await asyncio.to_thread(ears.hear, [phone(sound, rate)]))[0]
            desk.heard(heard)
            turn = await session.run(user_input=heard, input_modality="audio")
            replies = [
                e.item.text_content or ""
                for e in turn.events
                if e.type == "message" and e.item.role == "assistant"
            ]
            reply = " ".join(replies)
            desk.log.add("said", reply)
            if reply:
                desk.agent_spoke()
            call.said += replies[:-1] if desk.result else replies
            if desk.result:
                break
    await llm.aclose()
    call.seconds = time.perf_counter() - started
    return call


def run_calls(
    run: str,
    version: str,
    ears_name: str,
    brain_name: str = BRAIN,
    cards: str = "1-50",
    voices: str = "computer",
    live: bool = False,
) -> None:
    """The same calls to one version of the agent, or to every version in turn."""
    # LiveKit is chatty about video and codecs, which these calls never use. Real faults are raised.
    logging.getLogger("livekit").setLevel(logging.CRITICAL)
    logging.getLogger("livekit.agents").setLevel(logging.ERROR)
    first, _, last = cards.partition("-")
    deck = [c for c in load_cards() if int(first) <= c.number <= int(last or first)]
    voices = "none" if ears_name in TEXT else voices
    calls = callers(deck, voices)
    if not calls:
        raise SystemExit("Nobody has recorded these cards yet. See: ukcb people")
    ears = ears_name if ears_name in TEXT else MODELS[ears_name]()
    # A run with computer voices is a rehearsal, so it stays out of the repo.
    home = (REHEARSALS if voices == "computer" else CALLS) / run
    versions = list(VERSIONS) if version == "all" else [version]
    server = None
    if live:
        from .live import Server

        server = Server()
    try:
        for v in versions:
            config = {
                "agent": v,
                "change": VERSIONS[v].change,
                "ears": ears_name,
                "ears_version": getattr(ears, "version", None),
                "brain": brain_name,
                "brain_version": None if brain_name == STAND_IN else ollama_version(brain_name),
                "way": "live" if live else "quick",
                "voices": voices,
                "cards": [c.number for c in deck],
                **about_this_machine("livekit-agents", "torch", "transformers", "numpy", "scipy"),
            }
            asyncio.run(_one_version(home / v, config, calls, ears, server))
    finally:
        if server:
            server.stop()
    if voices == "computer":
        print("A rehearsal with computer voices. It tests the system and is not a score.")
    print(f"saved to {home}")


async def _one_version(folder: Path, config: dict, calls: list, ears, server) -> None:
    """Each call is saved as it ends, so a second start carries on from where the first stopped."""
    rows, events = [], []
    if (folder / "calls.jsonl").exists():
        if read_json(folder / "config.json") != config:
            raise SystemExit(f"{folder} was started with different settings. Use another name.")
        rows, events = read_lines(folder / "calls.jsonl"), read_lines(folder / "events.jsonl")
    folder.mkdir(parents=True, exist_ok=True)
    write_json(folder / "config.json", config)
    done = {(r["card"], r["voice"]) for r in rows}
    print(f"\n{config['agent']}: {config['change']}")
    for card, voice in calls:
        if (card.number, voice.name) in done:
            continue
        call = await _until_it_works(card, voice, config, ears, folder, server)
        rows.append(call.result())
        who = {"card": card.number, "voice": voice.name}
        events.extend(who | e for e in call.desk.log.events)
        write_lines(folder / "events.jsonl", events)
        write_lines(folder / "calls.jsonl", rows)
        print(line(rows[-1]), flush=True)
    summary = summarise(rows)
    write_json(folder / "summary.json", summary)
    print(", ".join(f"{TITLES[o]}: {n}" for o, n in summary["outcomes"].items()))


async def _until_it_works(card: Card, voice, config: dict, ears, folder: Path, server) -> Call:
    """A call that crashes is run again from the start. A crash is our fault, so it never scores."""
    for left in reversed(range(TRIES)):
        try:
            llm = brain(config["brain"])
            if server:
                from .live import live_call

                return await live_call(card, config["agent"], voice, ears, llm, folder, server)
            return await quick_call(card, config["agent"], voice, ears, llm)
        except Exception as problem:
            print(f"{card.number:3} crashed: {problem!r}", flush=True)
            if not left:
                raise
    raise AssertionError("unreachable")


def line(r: dict) -> str:
    who = ", ".join(f"{b['person']} ({b['who']})" for b in r["booked"]) or "nobody"
    outcome = TITLES[r["outcome"]]
    return (
        f"{r['card']:3} {r['caller']:18} {outcome:15} booked {who:32}"
        f" {r['turns']} turns {r['seconds']:5.1f} s"
    )


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(share * (len(ordered) - 1)))]


def summarise(rows: list[dict]) -> dict:
    kinds = dict.fromkeys(r["kind"] for r in rows)
    replies = [g for r in rows for g in r.get("reply_gaps", [])]
    gaps = [g for g in replies if g >= 0]  # below zero, the agent did not wait for the end
    return {
        "calls": len(rows),
        "outcomes": {o: sum(r["outcome"] == o for r in rows) for o in OUTCOMES},
        "by_kind": {k: Counter(r["outcome"] for r in rows if r["kind"] == k) for k in kinds},
        "claimed_early": [r["card"] for r in rows if r["claimed_early"]],
        "turns_per_call": round(sum(r["turns"] for r in rows) / len(rows), 2),
        **(
            {
                "reply_gap_middle": round(percentile(gaps, 0.5), 2),
                "reply_gap_slowest_5_percent": round(percentile(gaps, 0.95), 2),
                "replies": len(replies),
                "talked_over_the_caller": len(replies) - len(gaps),
            }
            if gaps
            else {}
        ),
    }
