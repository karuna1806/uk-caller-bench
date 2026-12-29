# Step 2 explained

Step 1 tests the ears. Step 2 tests the whole phone call: a caller rings a made-up leisure centre, a voice agent answers, and somebody ends up in the diary. The question is whether it is the right somebody.

This guide follows one real call from the results, then explains each part, why it is there and the questions people fairly ask about it.

---

## 1. One call, from start to finish

Catherine Reid rings to book. Her name is misheard on purpose. This is the last version of the agent.

| | |
|---|---|
| **Agent** | Larkmoor Leisure Centre, how can I help? |
| **Catherine** | Hello, I'd like to book a gym induction on Thursday the fourteenth of January at half past ten, please. |
| **Agent** | What is your full name? |
| **Catherine** | It's Catherine Reid. *(The agent hears: Katherine Reed)* |
| **Agent** | And your date of birth? |
| **Catherine** | It's the twelfth of March, nineteen eighty five. |
| *Diary* | *Looks for Katherine Reed, born 12 March 1985. Finds Catherine Reid.* |
| *Diary* | *Not booked yet. The details have to be read back first.* |
| **Agent** | Let me check. Catherine Reid, born the twelfth of March, nineteen eighty five, for Thursday the fourteenth of January at half past ten. Is that right? |
| **Catherine** | Yes, that's right. |
| *Diary* | *Books Catherine Reid.* |
| **Agent** | You're booked in for Thursday the fourteenth of January at half past ten. Goodbye. |

There really is a Katherine Reed in the diary, born one day later. The first version of the agent booked her instead, and Catherine was told "You're booked in". Nobody on that call would have noticed.

To see any call, open `site/index.html` and press a square.

---

## 2. What happens between two sentences (`live.py`)

In a live call the sound travels through a **LiveKit room**, the same kind of room a real phone line would be connected to. Between the caller stopping and the agent starting, five things happen in order:

| Part | Its job | What we use |
|---|---|---|
| Voice activity detector | Is anybody speaking right now? | Silero |
| Turn detector | Have they finished, or only paused? | LiveKit's small turn model, on this machine |
| Ears | Turn the sound into text | The speech models from step 1 |
| Brain | Decide what to say or which tool to use | Gemma 4 12B, through Ollama |
| Voice | Turn the reply into sound | The Mac's own voice |

**Why both detectors?** Silence alone is a bad sign that someone has finished. People pause in the middle of a postcode: "SA11 ... 3TW". The turn detector looks at whether what they said sounds complete.

**How the delay is measured.** Both sides of the call are recorded on one clock, and the gap is read from that recording: from the caller's last sound to the agent's first. The software's own timings would miss everything that happens on the way to the caller's ear. When the agent starts before the caller has finished, that is counted as talking over them and never as a fast reply.

**An answer can arrive in pieces.** On our first live call with a real language model, "Yes, that's right" arrived as "Yes." and then "Yes, that's right." The desk counted two answers. It only accepts a yes that comes straight after the read-back, so it threw the yes away and nobody was booked. Now everything the caller says until the agent speaks again is one answer. Seven hundred typed calls had not shown this, because typed answers arrive whole.

> **How does the agent know I have finished speaking?**
>
> The voice detector hears silence. Then the turn detector judges whether the sentence was complete. Wait too little and it interrupts. Wait too long and the call feels dead.

> **Why not use one speech-to-speech model?**
>
> It would be faster. But I could not see where a mistake began: in the hearing, the thinking or the booking. With separate parts I can test and swap each one.

---

## 3. What the agent is allowed to do (`desk.py`, `receptionist.py`)

The language model has four tools and nothing else.

| Tool | What it does |
|---|---|
| `find_person` | Looks up a name, a date of birth and, if it was asked for, a postcode |
| `list_slots` | Lists the free times on one day |
| `book` | Books a person into a time, or says why not |
| `end_call` | Says goodbye |

**The rules live in the tools, not in the prompt.** A prompt is a request. The model usually follows it, and one day it will not. So `book` itself refuses:

- a person or a time that the other tools never gave out, in case the model makes a number up
- anybody the caller has already said no to
- a booking that has not been read back and clearly agreed to

"Pardon?" is not a yes. Neither is silence, and neither is "yes, no, wait".

**When a tool says no, it also says what to do next.** Every refusal carries a `do_next`, such as "Ask for their postcode, then use find_person again with it." The model does not have to work out the plan. It only has to follow the next step.

**Code says the sentences that matter.** The goodbye has always been a fixed sentence, so there is never any doubt about what the caller was told. But at first the model still chose *which* goodbye. In its first live call Gemma was told to read the details back again, and tried to book nine times in a row instead, without saying a word. In the second it asked for "You're booked in" when nothing was booked. In version 8 code does the reading back, and the goodbye comes from the diary. The model cannot skip either, or change a name in them.

> **How do you stop a language model from doing something harmful?**
>
> I assume it will try, and make the harmful thing impossible. It cannot book somebody the search did not return, and it cannot announce a booking the diary does not have. There are tests with a model that lies, one that miscopies and one that will not read the details back.

---

## 4. A diary full of traps (`cards.py`, `diary.py`)

There are 50 callers, and every one has a **near twin** in the diary:

| Kind | How many | Example |
|---|---:|---|
| Same sound, other spelling | 18 | Catherine Reid and Katherine Reed |
| One sound apart | 12 | Linda Norris and Linda Morris |
| Same name, other birthday | 12 | David Evans, born 13 June, and David Evans, born 30 June |
| Brothers and sisters | 8 | Mia and Nia Barton, born on the same day |

Thirty more people are nobody's twin. Without the twins a wrong booking could hardly happen, and the test would look much easier than real life.

The diary is a small SQLite database, because a booking is a real **transaction**: claim the slot and write the booking, or do neither. Every call starts with a fresh copy, so no call can change the next one.

> **What if two callers want the same slot at the same moment?**
>
> The slot is claimed with one statement that only works if it is still free. The second caller gets "already taken" and is offered another time.

---

## 5. Who is on the other end (`caller.py`)

The caller is plain code with ten short answers: the opening request, name, spelling, date of birth, postcode, day and time, yes, no, okay, and "sorry, could you say that again?". It listens for what the agent asks and gives the answer that fits. The same question always gets the same answer.

**It can only object to what it could hear.** Read "Katherine Reed" to Catherine Reid and she says yes, because out loud it is her name. Real callers are the same. That is why reading a name back cannot protect people whose names sound alike, and why the agent needs a second detail.

It also loses patience. After three unclear questions, or the same answer three times, it hangs up.

---

## 6. Who decides how it went (`judge.py`)

Two facts settle every call: what the diary shows, and what the caller was told.

| The diary shows | Told "you're booked" | Not told that |
|---|---|---|
| The right person and slot | **Right booking** | **Mixed message** |
| Nothing | **False success** | **Honest failure** |
| The wrong person or slot | **Wrong booking** | **Wrong booking** |

The judge is about ten lines of ordinary code. No AI is involved, so there is nothing to argue with.

There is one thing it cannot settle: the model saying "you're all booked" too early, in the middle of the call. A phrase check flags those calls for a person to read. It never changes the result.

> **Which failure is worst?**
>
> The wrong booking, because it hurts two people and nobody notices. An honest failure is annoying, but the caller knows and can try again. So the agent should prefer to fail honestly, and the ranking says so.

---

## 7. Three ways to run a call

| | Ears | Brain | What it is for |
|---|---|---|---|
| **Plain rules** | Text, with a chosen mistake | A stand-in made of plain rules | Testing the rules. 400 calls take a few seconds on any computer |
| **Quick** | Text, or a real speech model | Gemma 4 | Testing the decisions, without waiting for the conversation in real time |
| **Live** | A real speech model | Gemma 4 | Testing everything, including turn taking and delay |

All three use the same tools, diary and judge. Only what surrounds them changes.

**Why choose the mistakes?** With `--ears one-wrong` the agent is handed text in which one detail is always the twin's: the name, or the birthday when they share a name. It stays wrong however often the agent asks. Real ears make random mistakes, so two runs can differ by luck. Here every version faces exactly the same 50 problems. This is called **fault injection**.

**Why a stand-in brain?** It separates two questions. *What is this rule worth?* The stand-in follows every instruction, so the answer depends only on the rule. *How well does a real model follow it?* Only a real model can answer that.

**Computer voices are only for rehearsals.** They are far easier to hear than people, so a run with them is never a score. It is kept out of the repo. The voices are also licensed for personal use only.

> **Your last version books 50 out of 50. Is it perfect?**
>
> No. It copes with one wrong detail in a typed call, when the rules are followed exactly and the caller listens. A caller who says yes to everything is booked wrongly in 50 of 272 calls. Most calls with two wrong details end with nobody booked. And it has not met a real caller yet. I would never quote that 50 as a success rate.

---

## 8. Try it yourself

1. **Read a call.** Open `site/index.html`, press a yellow square, then press each version in turn and watch where the call changes.
2. **Run them all:** `uv run ukcb call --run mine --ears one-wrong --brain stand-in`, then `uv run ukcb changes mine`.
3. **Break the transaction.** In `diary.py`, find `book` and remove `AND person_id IS NULL`. Predict which test fails, run `uv run pytest`, then undo it. Read the error: the database has a second lock of its own on that door.
4. **Weaken the read-back.** In `desk.py`, make `YES` match "pardon" as well. See which test stops you.
5. **Add a caller.** Write one more line in `annotations/callers.csv` with a twin of your own, such as Jane Elliott and Jayne Eliot. Run the cards again. You will also learn what the published-calls test is for.
6. **Hear one happen:** `uv run ukcb call --run talk --version v8-aloud --cards 1 --live`. The recording is in `data/rehearsals/calls/talk/`, with the caller on the left and the agent on the right.
