"""Speech models. Each one is a small class with one job: audio in, text out.

Three families, so a result is not just one company's habit:

- Whisper large v3 turbo, an open model that runs through PyTorch
- the recogniser built into macOS 26, through a small Swift helper
- Gemma 4 12B, a language model that can also listen

All three run on one laptop. No sound leaves it.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import platform
import subprocess
import tempfile
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np
import soundfile as sf

from .data import DATA
from .phone import MODEL_RATE

OLLAMA = "http://127.0.0.1:11434"


class SpeechModel(Protocol):
    name: str
    version: str
    device: str

    def hear(self, audio: list[np.ndarray], hints: Sequence[str] = ()) -> list[str]:
        """Text for each clip. Hints are names the speaker might say, for models that use them."""
        ...


class WhisperTurbo:
    name = "whisper-large-v3-turbo"
    title = "Whisper large v3 turbo"
    folder = DATA / "models" / "whisper-large-v3-turbo"

    def __init__(self, device: str | None = None):
        import torch
        from transformers import AutoProcessor, WhisperForConditionalGeneration

        self._torch = torch
        self.device = device or ("mps" if torch.backends.mps.is_available() else "cpu")
        self.dtype = torch.float32 if self.device == "cpu" else torch.float16
        self.version = (self.folder / "REVISION").read_text().strip()
        self.processor = AutoProcessor.from_pretrained(self.folder, local_files_only=True)
        self.model = (
            WhisperForConditionalGeneration.from_pretrained(
                self.folder, dtype=self.dtype, local_files_only=True
            )
            .to(self.device)
            .eval()
        )

    def hear(self, audio: list[np.ndarray], hints: Sequence[str] = ()) -> list[str]:
        """English only, most likely answer every time, so a rerun gives the same text."""
        inputs = self.processor(
            audio, sampling_rate=MODEL_RATE, return_tensors="pt", return_attention_mask=True
        ).to(self.device, self.dtype)
        extra = {}
        if hints:
            # Whisper reads this as "what was just said", which nudges it towards these spellings.
            extra["prompt_ids"] = self.processor.get_prompt_ids(
                ", ".join(hints) + ".", return_tensors="pt"
            ).to(self.device)
        with self._torch.inference_mode():
            tokens = self.model.generate(
                **inputs, **extra, language="en", task="transcribe", do_sample=False, num_beams=1
            )
        return [t.strip() for t in self.processor.batch_decode(tokens, skip_special_tokens=True)]


class AppleSpeech:
    name = "apple-speech-en-gb"
    title = "Apple Speech, British English (macOS 26)"
    device = "on this Mac"
    source = Path(__file__).parent / "native" / "apple_ears.swift"

    def __init__(self, device: str | None = None):
        build = subprocess.run(["sw_vers", "-buildVersion"], capture_output=True, text=True)
        self.version = f"macOS {platform.mac_ver()[0]} ({build.stdout.strip()})"
        self._helper = subprocess.Popen(
            [self._build(), "en-GB"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )

    def _build(self) -> str:
        """Compile the helper once. The name holds a fingerprint, so an edit forces a rebuild."""
        mark = hashlib.sha256(self.source.read_bytes()).hexdigest()[:12]
        program = DATA / "bin" / f"apple-ears-{mark}"
        if not program.exists():
            program.parent.mkdir(parents=True, exist_ok=True)
            command = ["swiftc", "-parse-as-library", "-O", str(self.source), "-o", str(program)]
            subprocess.run(command, check=True)
        return str(program)

    def hear(self, audio: list[np.ndarray], hints: Sequence[str] = ()) -> list[str]:
        heard = []
        with tempfile.TemporaryDirectory(prefix="ukcb-") as folder:
            for i, x in enumerate(audio):
                path = Path(folder) / f"{i}.wav"
                sf.write(path, x, MODEL_RATE)
                self._helper.stdin.write(
                    json.dumps({"wav": str(path), "hints": list(hints)}) + "\n"
                )
                self._helper.stdin.flush()
                answer = json.loads(self._helper.stdout.readline())
                if "error" in answer:
                    raise RuntimeError(f"Apple Speech: {answer['error']}")
                heard.append(answer["text"].strip())
        return heard


class GemmaEars:
    name = "gemma4-12b-audio"
    title = "Gemma 4 12B, listening directly"
    model = "gemma4:12b"
    device = "ollama"
    # Word for word from the model card, including the advice to put the sound after the text.
    prompt = (
        "Transcribe the following speech segment in English into English text.\n\n"
        "Follow these specific instructions for formatting the answer:\n"
        "* Only output the transcription, with no newlines.\n"
        "* When transcribing numbers, write the digits, i.e. write 1.7 and not one point seven, "
        "and write 3 instead of three."
    )

    def __init__(self, device: str | None = None):
        self.version = ollama_version(self.model)

    def hear(self, audio: list[np.ndarray], hints: Sequence[str] = ()) -> list[str]:
        prompt = self.prompt
        if hints:
            prompt += "\n* These names may come up: " + ", ".join(hints) + "."
        heard = []
        for x in audio:
            wav = io.BytesIO()
            sf.write(wav, x, MODEL_RATE, format="WAV", subtype="PCM_16")
            sound = {"data": base64.b64encode(wav.getvalue()).decode(), "format": "wav"}
            answer = ollama(
                "/v1/chat/completions",
                {
                    "model": self.model,
                    "temperature": 0,
                    "seed": 7,
                    "reasoning_effort": "none",
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {"type": "input_audio", "input_audio": sound},
                            ],
                        }
                    ],
                },
            )
            heard.append(answer["choices"][0]["message"]["content"].strip())
        return heard


def ollama(path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        OLLAMA + path,
        data=json.dumps(body).encode() if body else None,
        headers={"content-type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=300) as reply:
        return json.loads(reply.read())


def ollama_version(model: str) -> str:
    """The model's fingerprint, because a name such as gemma4:12b can be updated later."""
    for m in ollama("/api/tags")["models"]:
        if m["name"] == model:
            return m["digest"]
    raise RuntimeError(f"{model} is not installed. Run: ollama pull {model}")


MODELS = {m.name: m for m in (WhisperTurbo, AppleSpeech, GemmaEars)}
