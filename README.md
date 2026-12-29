# UK Caller Bench

**When a British caller gives their details over the phone, does voice AI get them right?**

Write one name wrongly and you can book the wrong person. This project measures how often speech models do that, then builds a voice agent that has to cope with it. Everything runs on one laptop, with no paid services.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/callers-dark.svg">
  <img src="site/callers-light.svg" alt="Fifty callers and eight versions of the agent. With one misheard detail in every call, the first version books the wrong person 38 times. The last three versions book all 50 correctly.">
</picture>

*Fifty callers, eight versions of one agent. In every call one detail is misheard on purpose, however often the agent asks. Each version keeps the rules above it and adds one.*

The full page has a listening test, every answer and every call. Open `site/index.html`.

## What it shows so far

### The same score can hide a very different risk

Three speech models heard the same 246 recordings, which hold 85 names, places and dates.

| Speech model | Audio | Right | Same sound, other spelling | Misheard |
|---|---|---:|---:|---:|
| Apple Speech | clean | 68 | 11 | 6 |
| | phone | 65 | 13 | 7 |
| Gemma 4 12B | clean | 73 | 2 | 10 |
| | phone | 69 | 4 | 12 |
| Whisper large v3 turbo | clean | 73 | 10 | 2 |
| | phone | 72 | 10 | 3 |

On clean audio Whisper and Gemma both got 73 right. The other 12 are where they differ. Whisper wrote Zack for Zak, and a good search still finds that person. Gemma wrote Perth for Bath, and South Kensington for South Kenton. Those look like good answers, so nobody would check them.

The models are listed by name. Two speakers are enough to test the tool and far too few to rank anything.

### One misheard detail does not have to cost a booking

- **Searching by sound changed nothing on its own.** Both people now fit, and the closer spelling still won.
- **Asking for the date of birth fixed 30 calls and made 12 worse.** When two people share a name and the birthday is what was misheard, the agent becomes sure about the wrong one.
- **Reading the details back stopped every wrong booking,** but 20 callers rang off with nothing.
- **Remembering a "no" helped 8 of those 20, and asking for the postcode helped the other 12.**
- **The last two rules are for the language model's own mistakes.** On its second live call, Gemma told a caller "You're booked in" when nothing was booked. Now code says that sentence, and only when the diary agrees.

### The safety rests on one rule, and on the caller

Then each rule was taken away again, one at a time, and the same callers rang with every mix of misheard details: 1,072 calls to each agent.

- **Only the read-back keeps the wrong person out of the diary.** Without it, 354 of those calls booked somebody else. Without any other rule, none did.
- **Searching by sound was worth having after all.** It makes no difference when one detail is misheard. When two are, every booking that was saved needed it.
- **It all depends on the caller listening.** If they say yes to everything, the last version books the wrong person in 50 of 272 calls, as many as with no read-back at all.

All of these calls are typed, and plain rules play the language model's part. They show what each rule is worth. They are not a score for real calls.

### Whisper has probably met this test before

The public transcripts have no full stops, and on the clean recordings Whisper left them out too: only 3 of its 246 answers end with punctuation. When computer voices read 60 of the same sentences, all 60 did. So its scores here are a best case. Every model gets this check, and Apple Speech shows no sign of it.

## Try it

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). This makes the 400 calls in the picture again in a few seconds. It needs no model, no recordings and no account, only about 450 MB of Python packages.

```bash
uv sync --extra agent
uv run ukcb call --run mine --ears one-wrong --brain stand-in
uv run ukcb changes mine
```

`uv run ukcb rules` takes the rules away again. That is 10,752 calls and about a minute.

To test a speech model yourself (a 1.7 GB download, then about three minutes on an M5 Mac):

```bash
uv sync --all-extras
uv run ukcb fetch midlands_english_female whisper-large-v3-turbo
uv run ukcb hear midlands_english_female --run mine-heard
uv run ukcb score mine-heard
```

To test a model of your own, written in any language and running anywhere:

```bash
uv run ukcb export midlands_english_female --to my-test    # the sound, clean and phone, and a sheet
# write what your model hears in the second column of my-test/answers.csv
uv run ukcb mark my-test/answers.csv --run my-model --model "My model 2"
uv run ukcb compare my-model pilot-midlands-female-whisper-turbo
```

To let a real language model answer the phone, on a Mac with 24 GB of memory:

```bash
brew install livekit ollama && ollama pull gemma4:12b
uv run ukcb call --run talk --version v8-aloud --cards 1-5 --live
```

That last command runs whole spoken calls in a private LiveKit room, with computer voices as the callers. Both sides are recorded. Runs with computer voices are rehearsals, so they are kept out of the results.

## Where to look

| Question | File |
|---|---|
| What does the phone line do to a voice? | [`phone.py`](src/ukcb/phone.py), checked against a second codec for all 65,536 possible values |
| How is an answer marked? | [`score.py`](src/ukcb/score.py), fixed rules and no AI judge |
| What stops the agent booking the wrong person? | [`agent/desk.py`](src/ukcb/agent/desk.py). The rules are in code, because a prompt is only a request |
| Who decides how a call went? | [`agent/judge.py`](src/ukcb/agent/judge.py), from what the diary shows and what the caller was told |
| How is the delay before each reply measured? | [`agent/live.py`](src/ukcb/agent/live.py), from the recording and not from the software's own clock |
| How does somebody take back their voice? | [`people.py`](src/ukcb/people.py), one command removes their sound and every result it touched |

`uv run pytest` marks every published answer again and replays all 800 published calls word for word. If a number on this page no longer came from the code, a test would fail.

## What it cannot show yet

- **Anything about accents.** Two speakers so far. The labels for all 120 in the public set are ready.
- **How often callers do not listen.** The agent's last check is worth as much as the caller's attention.
- **How the agent does with real voices.** That waits for volunteers. The page they will use is in `site/record/`, and nothing they record leaves their device until they choose to send it.
- **How a real phone network sounds.** The line is simulated.
- **A settled "same sound" list.** It was written after reading the answers, so a second person has to check it. The "right" column does not depend on it.

## Read more

- [Design](docs/design.md): the whole plan, every decision and why
- [Step 1 explained](docs/step-1-explained.md): testing the ears
- [Step 2 explained](docs/step-2-explained.md): the voice agent and how a call is judged
- [Step 3 explained](docs/step-3-explained.md): the eight versions, and what each rule was worth

## Credit and licences

Recordings and sentences come from [SLR83](https://www.openslr.org/83/), "Open-source Multi-speaker Corpora of the English Accents in the British Isles" (Demirsahin and others, 2020), by Google, under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). What is adapted from them, in `annotations/`, `runs/` and `site/`, is shared under the same licence.

The code is under the [MIT licence](LICENSE). The word error rate uses a copy of the English normaliser in Hugging Face Transformers (Apache 2.0) and OpenAI's spelling list (MIT), both in `src/ukcb/vendor/` with their licences. The page is set in [Hanken Grotesk](src/ukcb/site/OFL.txt), under the Open Font Licence.

Everyone in the diary is made up. No customer data, client names or company code are used anywhere in this project.
