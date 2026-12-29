"""The voice agent. LiveKit runs the conversation, Gemma decides what to do, the desk does it.

The same agent runs in both kinds of test: quick calls, where text goes straight in, and live
calls, where it listens and speaks in a real LiveKit room.
"""

from __future__ import annotations

from typing import Literal

from livekit.agents import Agent, RunContext, function_tool, llm
from livekit.agents.llm import FunctionTool
from livekit.plugins import openai

from ..hear import OLLAMA
from .desk import GREETING, Desk, instructions
from .stand_in import StandIn

BRAIN = "gemma4:12b"
STAND_IN = "stand-in"  # plain rules in place of a model, to test everything around it
STEPS = 8  # look up, list, book and end the call can all follow one answer


def brain(name: str = BRAIN) -> llm.LLM:
    """A model on this machine through Ollama. Same words in, same words out."""
    if name == STAND_IN:
        return StandIn()
    return openai.LLM(
        model=name,
        base_url=f"{OLLAMA}/v1",
        api_key="ollama",
        temperature=0,
        reasoning_effort="none",
        # A reply is one short sentence. The limit stops a model that starts reciting its orders.
        extra_body={"seed": 7, "max_tokens": 160},
    )


def tools(desk: Desk) -> list[FunctionTool]:
    log = desk.log

    def did(name: str, given: dict, answer: str) -> str:
        log.add("tool_call", {"tool": name, **given})
        log.add("tool_result", answer)
        return answer

    def speaks(context: RunContext, answer: str) -> str | llm.ToolResult:
        """If the desk has something to say, code says it, and the model is not asked to add to it."""
        if desk.words is None:
            return answer
        context.session.say(desk.words, allow_interruptions=desk.result is None)
        desk.words = None
        return llm.ToolResult(answer, reply_required=False)

    @function_tool(name="find_person")
    async def by_name(first_name: str, last_name: str) -> str:
        """Look the caller up in the diary.

        Args:
            first_name: The first name, exactly as you heard it
            last_name: The surname, exactly as you heard it
        """
        given = {"first_name": first_name, "last_name": last_name}
        return did("find_person", given, desk.find_person(**given))

    @function_tool(name="find_person")
    async def by_name_and_birthday(first_name: str, last_name: str, date_of_birth: str) -> str:
        """Look the caller up in the diary. Ask for their name and date of birth first.

        Args:
            first_name: The first name, exactly as you heard it
            last_name: The surname, exactly as you heard it
            date_of_birth: Written as YYYY-MM-DD
        """
        given = {"first_name": first_name, "last_name": last_name, "date_of_birth": date_of_birth}
        return did("find_person", given, desk.find_person(**given))

    @function_tool(name="find_person")
    async def by_any_two(
        first_name: str, last_name: str, date_of_birth: str, postcode: str = ""
    ) -> str:
        """Look the caller up in the diary. Ask for their name and date of birth first.

        Args:
            first_name: The first name, exactly as you heard it
            last_name: The surname, exactly as you heard it
            date_of_birth: Written as YYYY-MM-DD
            postcode: Leave this empty until a do_next tells you to ask for it
        """
        given = {"first_name": first_name, "last_name": last_name, "date_of_birth": date_of_birth}
        given |= {"postcode": postcode} if postcode else {}
        return did("find_person", given, desk.find_person(**given))

    @function_tool
    async def list_slots(day: str) -> str:
        """List the free times on one day.

        Args:
            day: Written as YYYY-MM-DD
        """
        return did("list_slots", {"day": day}, desk.list_slots(day))

    @function_tool
    async def book(context: RunContext, person_id: int, slot_id: int) -> str | llm.ToolResult:
        """Book a free time for the person you found.

        Args:
            person_id: The number find_person gave you
            slot_id: The number list_slots gave you for the time they asked for
        """
        given = {"person_id": person_id, "slot_id": slot_id}
        return speaks(context, did("book", given, desk.book(**given)))

    @function_tool
    async def end_call(
        context: RunContext, result: Literal["booked", "not_booked"]
    ) -> str | llm.ToolResult:
        """Say goodbye and hang up. Use this to finish every call.

        Args:
            result: "booked" only if book worked, otherwise "not_booked"
        """
        return speaks(context, did("end_call", {"result": result}, desk.end_call(result)))

    find_person = by_name
    if "birthday" in desk.rules:
        find_person = by_any_two if "postcode" in desk.rules else by_name_and_birthday
    return [find_person, list_slots, book, end_call]


class Receptionist(Agent):
    def __init__(self, desk: Desk):
        super().__init__(instructions=instructions(desk.version), tools=tools(desk))
        self.desk = desk

    async def on_enter(self) -> None:
        self.session.say(GREETING)
