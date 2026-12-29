"""Live calls: a real LiveKit room, sound in both directions, in real time.

Quick calls test what the agent decides. These test everything around it: hearing when the
caller starts and stops, waiting long enough but not too long, and how long the silence lasts
before the agent speaks. Both sides of the call are recorded, and the silence is measured from
that recording, because the caller's ear is the only clock that matters.
"""

from __future__ import annotations

import asyncio
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf
from livekit import api, rtc
from livekit.agents import AgentSession, inference, stt, tts, utils
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS
from livekit.agents.voice import room_io

from ..phone import MODEL_RATE, phone
from .caller import Caller
from .calls import MAX_TURNS, TEXT, WAIT, Call, new_call
from .cards import Card
from .desk import GREETING
from .receptionist import STEPS, Receptionist
from .voices import RATE, speak

AGENT_VOICE = "Karen"
FRAME = MODEL_RATE // 50  # 20 ms, the usual size of one packet of phone sound
REACTION = 0.5  # seconds a person waits before answering
PATIENCE = 45.0  # seconds of silence before a caller hangs up
LOUD = 0.01  # about -40 dBFS: louder than this is speech, quieter is the line


class Server:
    """A private LiveKit server on this machine. It starts with the run and stops with it."""

    def __init__(self):
        program = shutil.which("livekit-server")
        if not program:
            raise SystemExit("Live calls need the LiveKit server. Install it: brew install livekit")
        self.key, self.secret = f"key{secrets.token_hex(6)}", secrets.token_hex(24)
        port, tcp, udp = (self._free_port() for _ in range(3))
        self.url = f"ws://127.0.0.1:{port}"
        settings = (
            f"port: {port}\nbind_addresses: [127.0.0.1]\nkeys: {{{self.key}: {self.secret}}}\n"
            f"rtc: {{tcp_port: {tcp}, udp_port: {udp}, use_external_ip: false}}\n"
            "logging: {level: error}\n"
        )
        self._process = subprocess.Popen(
            [program, "--config-body", settings, "--node-ip", "127.0.0.1"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self._wait(f"http://127.0.0.1:{port}")

    @staticmethod
    def _free_port() -> int:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    @staticmethod
    def _wait(url: str) -> None:
        for _ in range(100):
            try:
                urllib.request.urlopen(url, timeout=1).close()
                return
            except OSError:
                time.sleep(0.1)
        raise SystemExit("The LiveKit server did not start.")

    def token(self, who: str, room: str) -> str:
        grants = api.VideoGrants(room_join=True, room=room)
        token = api.AccessToken(self.key, self.secret).with_identity(who).with_grants(grants)
        return token.with_kind("agent" if who == "agent" else "standard").to_jwt()

    def stop(self) -> None:
        self._process.terminate()
        self._process.wait(timeout=10)


class Ears(stt.STT):
    """Lets LiveKit use one of our speech models. The voice detector decides when to call it."""

    def __init__(self, model):
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))
        self._speech_model = model

    @property
    def model(self) -> str:
        return self._speech_model.name

    async def _recognize_impl(self, buffer, *, language=None, conn_options=None) -> stt.SpeechEvent:
        frame = rtc.combine_audio_frames(buffer)
        sound = np.frombuffer(frame.data, dtype=np.int16).astype(np.float32) / 32768
        if frame.sample_rate != MODEL_RATE:
            raise ValueError(f"expected {MODEL_RATE} samples a second, got {frame.sample_rate}")
        text = (await asyncio.to_thread(self._speech_model.hear, [sound]))[0]
        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            alternatives=[stt.SpeechData(language="en", text=text)],
        )


class Voice(tts.TTS):
    """The Mac's own voice. The caller reads the agent's words, so this cannot change an outcome."""

    def __init__(self, voice: str = AGENT_VOICE):
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False), sample_rate=RATE, num_channels=1
        )
        self.voice = voice

    def synthesize(self, text: str, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        return Speech(tts=self, input_text=text, conn_options=conn_options)


class Speech(tts.ChunkedStream):
    def _make(self) -> np.ndarray:
        # The greeting never changes, so it is made once. Everything else is made fresh, or the
        # measured delay would be shorter than a real caller's.
        if self.input_text.strip() == GREETING:
            return speak(GREETING, self._tts.voice)
        with tempfile.TemporaryDirectory(prefix="ukcb-") as folder:
            path = Path(folder) / "said.wav"
            form = ["--file-format=WAVE", f"--data-format=LEI16@{RATE}"]
            command = ["say", "-v", self._tts.voice, "-o", str(path), *form, self.input_text]
            subprocess.run(command, check=True)
            return sf.read(path, dtype="float64")[0]

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        sound = await asyncio.to_thread(self._make)
        output_emitter.initialize(
            request_id=utils.shortuuid(), sample_rate=RATE, num_channels=1, mime_type="audio/pcm"
        )
        output_emitter.push((sound * 32767).astype(np.int16).tobytes())
        output_emitter.flush()


class Line:
    """The caller's end of the phone line. It is never silent for LiveKit: like a real line, it
    keeps sending even when nobody speaks. It also records both sides on one clock."""

    def __init__(self, room: rtc.Room, clock):
        self.room, self.clock = room, clock
        self.source = rtc.AudioSource(MODEL_RATE, 1, queue_size_ms=60)
        self.sent: list[np.ndarray] = []
        self.received: list[tuple[float, np.ndarray]] = []
        self.spoke: list[tuple[float, float]] = []  # when each clip starts and ends, in seconds
        self.started = 0.0
        self._clips: asyncio.Queue[tuple[np.ndarray, asyncio.Future]] = asyncio.Queue()
        self._tasks: list[asyncio.Task] = []
        room.on("track_subscribed", self._on_track)

    def _on_track(self, track: rtc.Track, *_) -> None:
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            self._tasks.append(asyncio.create_task(self._listen(track)))

    async def open(self) -> None:
        track = rtc.LocalAudioTrack.create_audio_track("caller", self.source)
        options = rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE, dtx=False)
        await self.room.local_participant.publish_track(track, options)
        self.started = self.clock()
        self._tasks.append(asyncio.create_task(self._send()))

    async def _send(self) -> None:
        silence = np.zeros(FRAME, dtype=np.int16)
        while True:
            try:
                sound, done = self._clips.get_nowait()
            except asyncio.QueueEmpty:
                await self._push(silence)
                continue
            pcm = (np.clip(sound, -1, 1) * 32767).astype(np.int16)
            loud = np.flatnonzero(np.abs(sound) > LOUD)
            before = sum(map(len, self.sent))
            for i in range(0, len(pcm), FRAME):
                await self._push(np.pad(pcm[i : i + FRAME], (0, max(0, FRAME - len(pcm[i:])))))
            first, last = (before + int(loud[0])), (before + int(loud[-1]) + 1)
            self.spoke.append((first / MODEL_RATE, last / MODEL_RATE))
            done.set_result(None)

    async def _push(self, pcm: np.ndarray) -> None:
        self.sent.append(pcm)
        await self.source.capture_frame(rtc.AudioFrame(pcm.tobytes(), MODEL_RATE, 1, len(pcm)))

    async def _listen(self, track: rtc.Track) -> None:
        async for event in rtc.AudioStream.from_track(track=track, sample_rate=MODEL_RATE):
            pcm = np.frombuffer(event.frame.data, dtype=np.int16).copy()
            self.received.append((self.clock() - self.started, pcm))

    async def say(self, sound: np.ndarray) -> None:
        done = asyncio.get_running_loop().create_future()
        await self._clips.put((sound, done))
        await done

    def recording(self) -> np.ndarray:
        """Two channels on one clock: the caller on the left, the agent on the right."""
        caller = np.concatenate(self.sent).astype(np.float32) / 32768
        agent = np.zeros(len(caller) + MODEL_RATE, dtype=np.float32)
        cursor = 0
        for arrived, pcm in self.received:
            expected = int(arrived * MODEL_RATE) - len(pcm)
            # Packets arrive in small bunches. Only a real break moves the place in the recording.
            cursor = expected if abs(expected - cursor) > MODEL_RATE // 5 else cursor
            end = min(cursor + len(pcm), len(agent))
            if 0 <= cursor < end:
                agent[cursor:end] = pcm[: end - cursor].astype(np.float32) / 32768
            cursor += len(pcm)
        return np.stack([caller, agent[: len(caller)]], axis=1)

    async def close(self) -> None:
        await utils.aio.cancel_and_wait(*self._tasks)
        await self.source.aclose()


def reply_gaps(recording: np.ndarray, spoke: list[tuple[float, float]]) -> list[float]:
    """Seconds between the caller's last sound and the agent's first, for each thing they said.

    Below zero means the agent talked over the end of what the caller was saying.
    """
    agent = recording[:, 1]
    size = MODEL_RATE // 100  # look in steps of 10 ms
    steps = np.sqrt((agent[: len(agent) // size * size].reshape(-1, size) ** 2).mean(axis=1))
    loud = np.flatnonzero(steps > LOUD) / 100
    gaps = []
    for i, (start, end) in enumerate(spoke):
        until = spoke[i + 1][0] if i + 1 < len(spoke) else len(agent) / MODEL_RATE
        reply = loud[(loud > start) & (loud < until)]
        if len(reply):
            gaps.append(float(reply[0] - end))
    return gaps


class LiveReceptionist(Receptionist):
    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:
        self.desk.heard(new_message.text_content or "")


async def live_call(
    card: Card, version: str, voice, ears, llm, folder: Path, server: Server
) -> Call:
    if ears in TEXT:
        raise SystemExit("Live calls need a real speech model. Use --ears with a model's name.")
    call = new_call(card, version, voice.name)
    desk, caller, log = call.desk, Caller(card), call.desk.log
    room_name = f"card-{card.number}-{secrets.token_hex(3)}"
    here, there = rtc.Room(), rtc.Room()  # the agent's end and the caller's end
    line = Line(there, log.clock)
    session = AgentSession(
        stt=Ears(ears),
        vad=inference.VAD(model="silero"),
        llm=llm,
        tts=Voice(),
        max_tool_steps=STEPS,
        aec_warmup_duration=None,
        conn_options=WAIT,
        turn_handling={
            # The small turn detector that ships with LiveKit. It runs here, not in their cloud.
            "turn_detection": inference.TurnDetector(version="v1-mini"),
            "interruption": {"mode": "vad"},
        },
    )
    said: list[str] = []
    quiet_since = log.clock()
    state = "starting"

    @session.on("agent_state_changed")
    def _(event) -> None:
        nonlocal quiet_since, state
        state, quiet_since = event.new_state, log.clock()
        if state == "speaking":
            desk.agent_spoke()

    @session.on("conversation_item_added")
    def _(event) -> None:
        if getattr(event.item, "role", None) == "assistant":
            text = event.item.text_content or ""
            began = event.item.metrics.get("started_speaking_at")
            log.add("said", text, ago=time.time() - began if began else 0.0)
            said.append(text)
            if desk.result is None and text != GREETING:
                call.said.append(text)

    async def agents_turn() -> str:
        """Wait until the agent has said something and then stayed quiet."""
        waited = log.clock()
        while log.clock() - waited < PATIENCE:
            await asyncio.sleep(0.02)
            if said and state == "listening" and log.clock() - quiet_since > REACTION:
                words = " ".join(said)
                said.clear()
                return words
        return ""

    await here.connect(server.url, server.token("agent", room_name))
    await there.connect(server.url, server.token("caller", room_name))
    await line.open()
    log.start = line.started
    try:
        options = room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(sample_rate=MODEL_RATE, pre_connect_audio=False),
            participant_identity="caller",
        )
        await session.start(LiveReceptionist(desk), room=here, room_options=options, record=False)
        for _ in range(MAX_TURNS):
            reply = await agents_turn()
            clips = caller.answer(reply) if reply else []
            if not clips:
                break
            sound, rate, words = await asyncio.to_thread(voice.say, card, clips)
            log.add("spoke", words)
            await line.say(phone(sound, rate))
    finally:
        call.seconds = log.clock() - line.started
        await session.aclose()
        await line.close()
        await there.disconnect()
        await here.disconnect()
        await llm.aclose()
    log.events.sort(key=lambda e: e["at_ms"])
    recording = line.recording()
    call.gaps = reply_gaps(recording, line.spoke)
    path = folder / "audio" / f"{voice.name.split()[0].lower()}-{card.number:02}.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(path, recording, MODEL_RATE, subtype="PCM_16")
    return call
