"""Plays the language model's part with a few plain rules.

With it a whole call takes milliseconds, on any machine, with nothing to download. That is
enough to test the desk, the diary, the caller and the judge on every change. It understands
only this caller's scripted lines, so it says nothing about how well a real model would do.
"""

from __future__ import annotations

import json
import re

from livekit.agents import llm
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

from ..score import dates
from .caller import times

POSTCODE = re.compile(r"It's ([A-Z0-9][A-Z0-9 ,]+)\.$", re.MULTILINE)
NAME = re.compile(r"(?:^|It's |name's )([A-Z][a-z]+) ([A-Z][a-z]+)\.$", re.MULTILINE)


class StandIn(llm.LLM):
    """It can also be told to misbehave, in the four ways we have seen or feared."""

    def __init__(self, blurts: str = "", lies=False, miscopies=False, pushes=False):
        super().__init__()
        self.blurts = blurts  # something it says as soon as it has booked
        self.lies = lies  # says "booked" at once without booking anything
        self.miscopies = miscopies  # drops a character from every postcode, as Gemma once did
        self.pushes = pushes  # told to read the details back, it tries to book again instead
        self.person = self.slot = 0

    def chat(self, *, chat_ctx, tools=None, conn_options=DEFAULT_API_CONNECT_OPTIONS, **_):
        return Reply(self, chat_ctx=chat_ctx, tools=tools or [], conn_options=conn_options)


class Reply(llm.LLMStream):
    async def _run(self) -> None:
        said, call = self._decide()
        calls = []
        if call:
            name, given = call
            number = f"c{len(self._chat_ctx.items)}"
            calls = [llm.FunctionToolCall(name=name, arguments=json.dumps(given), call_id=number)]
        delta = llm.ChoiceDelta(role="assistant", content=said, tool_calls=calls)
        self._event_ch.send_nowait(llm.ChatChunk(id="stand-in", delta=delta))

    def _decide(self) -> tuple[str | None, tuple[str, dict] | None]:
        """What to say, and which tool to use. Only one of them, as a rule."""
        me: StandIn = self._llm
        if me.lies:
            return None, ("end_call", {"result": "booked"})
        items = self._chat_ctx.items
        heard = [i.text_content for i in items if i.type == "message" and i.role == "user"]
        if items[-1].type == "function_call_output":
            # The day and time come from the sentence that asked for them. Otherwise "nineteen
            # eighty five" sounds like five o'clock.
            asked = next(h for h in reversed(heard) if any(not d[2] for d in dates(h)))
            return self._after_tool(me, json.loads(items[-1].output), asked)
        if heard[-1].startswith("Yes"):
            return None, ("book", {"person_id": me.person, "slot_id": me.slot})
        names = NAME.findall("\n".join(heard))
        if not names:
            return "What is your full name?", None
        given = dict(zip(("first_name", "last_name"), names[-1], strict=True))
        if self._wants_birthday():
            born = [d for d in dates(" ".join(heard)) if d[2]]
            if not born:
                return "And your date of birth?", None
            day, month, year = born[-1]
            given["date_of_birth"] = f"{year}-{month:02}-{day:02}"
        if postcode := POSTCODE.findall("\n".join(heard)):
            given["postcode"] = (
                postcode[-1][:4] + postcode[-1][6:] if me.miscopies else postcode[-1]
            )
        return None, ("find_person", given)

    @staticmethod
    def _after_tool(me: StandIn, answer: dict, asked: str) -> tuple[str | None, tuple | None]:
        if "say_exactly" in answer and not me.pushes:
            return answer["say_exactly"], None
        if "say_exactly" in answer:
            return None, ("book", {"person_id": me.person, "slot_id": me.slot})
        if answer.get("result") == "found":
            me.person = answer["person_id"]
            day, month, _ = next(d for d in dates(asked) if not d[2])
            return None, ("list_slots", {"day": f"2027-{month:02}-{day:02}"})
        if "free" in answer:
            free = {tuple(map(int, s["time"].split(":"))): s["slot_id"] for s in answer["free"]}
            me.slot = next(slot for time, slot in free.items() if time in times(asked))
            return None, ("book", {"person_id": me.person, "slot_id": me.slot})
        if answer.get("result") == "booked":
            return me.blurts or None, ("end_call", {"result": "booked"})
        if "end_call with not_booked" in answer["do_next"]:
            return None, ("end_call", {"result": "not_booked"})
        if "postcode" in answer["do_next"]:
            return "What is your postcode?", None
        return "Sorry, could you tell me your full name once more?", None

    def _wants_birthday(self) -> bool:
        find = next(t for t in self._tools if t.info.name == "find_person")
        schema = llm.utils.build_legacy_openai_schema(find)["function"]["parameters"]
        return "date_of_birth" in schema["properties"]
