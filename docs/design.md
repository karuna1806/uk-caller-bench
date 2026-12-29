# UK Caller Bench: end-to-end design and architecture

**The question:** when a British caller gives their details over the phone, does a voice agent book the right person?

| | |
|---|---|
| Status | Steps 1 to 3 are built. Step 1 has run on a small sample (2 speakers). Steps 2 and 3 have run with typed calls and plain rules in place of the language model. The recording page for step 4 is built and waits for volunteers. |
| Budget | £0. Everything runs on one Mac (Apple M5, 24 GB) or on free services. |

**Contents:** [1 What this is](#1-what-this-is-and-what-it-is-not) · [2 Whole system](#2-the-whole-system) · [3 What is measured](#3-what-is-measured) · [4 Step 1](#4-step-1-measure-the-speech-models) · [5 Step 2](#5-step-2-build-the-agent) · [6 Step 3](#6-step-3-improve-it-one-change-at-a-time) · [7 Step 4](#7-step-4-open-it-to-everyone) · [8 Data model](#8-data-model) · [9 Decision log](#9-decision-log) · [10 Repo layout](#10-repo-layout) · [11 Testing](#11-testing-and-repeatability) · [12 Risks](#12-risks-and-limits) · [13 Build order](#13-build-order) · [14 Fair questions](#14-fair-questions)

---

## 1. What this is, and what it is not

**It is** a public test, plus a voice agent built to pass it.

1. **Measure** how often speech models get a British caller's details right, in clean audio and over a phone line.
2. **Build** a voice agent that takes the call and makes a booking in a fake diary.
3. **Improve** the agent and publish the before and after numbers.
4. **Open it up** with new recordings and a public leaderboard.

**It is not** a new speech model, a ranking of accents from good to bad, or a product for any one industry.

**The rule behind every choice:** any number we publish must trace back to one recording that someone else can replay.

**Boundary:** only public data or volunteer data. No employer code, prompts, recordings or client names, ever.

---

## 2. The whole system

```mermaid
flowchart LR
    subgraph IN[Recordings]
        A1[Public set<br/>120 speakers]
        A2[New recordings<br/>10 people, then more]
        L[Labels<br/>names, places, dates]
    end
    subgraph S1[Step 1: measure]
        P[Phone line<br/>simulator]
        R[Speech models]
        SC[Scorer]
    end
    subgraph S2[Step 2: agent]
        C[Caller<br/>simulator]
        AG[Voice agent<br/>on LiveKit]
        D[(Fake diary)]
        J[Judge]
    end
    RUN[(Run folder<br/>every answer kept)]
    LB[Report and<br/>leaderboard]

    A1 --> P
    A2 --> P
    P -->|clean and phone audio| R
    R -->|text| SC
    L --> SC
    SC -->|right or wrong per detail| RUN
    A2 --> C
    C <-->|live audio| AG
    AG -->|books| D
    D -->|what was booked| J
    C -->|who should be booked| J
    J -->|one outcome per call| RUN
    RUN --> LB
    RUN -->|step 3: what to fix next| AG
```

Two test paths feed one store:

- **Top path (step 1)** tests the ears only. It is cheap, fast and finds which details get misheard.
- **Bottom path (step 2)** tests the whole call. It finds whether a mishearing turns into a wrong booking.

The gap between the two is the interesting part. A good agent can recover from a mishearing. A bad one books the wrong person and sounds confident.

---

## 3. What is measured

### 3.1 Details (step 1)

| Detail | Example | Counts as right when |
|---|---|---|
| Person's name | Call Callie Murray | The spelling matches, ignoring capitals, accents, apostrophes and hyphens |
| UK place | from Urmston to Birkenhead Central | Same rule as names |
| Date | the eighteenth of April | Day and month both match (and year, if said), however they are written |
| Step 4 adds | postcode, date of birth, spelled surname, phone number | Every character matches |

Each name or place gets one of three marks:

- **Right:** same spelling.
- **Same sound:** a spelling that a person who heard the name correctly could fairly write, such as Katherine for Catherine. These come from a short list checked by hand (`annotations/same_sound.csv`), and are counted separately because a good search could still find the record.
- **Wrong:** anything else.

The headline number is always **right**, so nobody can raise a score by adding to the list. The list only decides how the rest is split. That matters, because most of its place entries were added after reading the answers. Before a full run is published, a second person checks the list with `ukcb review`, which never says which model wrote what.

Word error rate is reported too, so results can be compared with other work. It never decides the ranking.

### 3.2 Calls (step 2)

Two facts decide every call: what the diary shows, and whether the caller was told "you're booked". Together they cover every case:

| The diary shows | Told "you're booked" | Not told that |
|---|---|---|
| The right person in the right slot | **Right booking** | **Mixed message** |
| Nothing | **False success** | **Honest failure** |
| The wrong person or the wrong slot | **Wrong booking** | **Wrong booking** |

| Outcome | How bad |
|---|---|
| Right booking | Good |
| Honest failure | Annoying, but the caller can try again |
| Mixed message | Bad. They may book twice, or not turn up |
| False success | Bad. Nobody notices until the day |
| Wrong booking | Worst. It affects two people |

Ranking uses right bookings first. Wrong bookings and false successes are always shown beside it, so an agent cannot win by guessing.

### 3.3 Speed (step 2)

The gap between the caller finishing and the agent starting to speak, read from the recording of the call. Report the middle value and the slowest 5%. An agent that starts too early is counted as talking over the caller, never as a fast reply.

### 3.4 How sure we are

- Every percentage has a 95% range.
- Recordings by the same person are not independent, so ranges for groups come from resampling **speakers**, not clips.
- Clean and phone results are compared on the **same clips**, so the only thing that changed is the line.
- No group is ranked with fewer than 10 speakers.

---

## 4. Step 1: measure the speech models

```mermaid
flowchart LR
    W[Studio recording<br/>48 kHz] --> LV[Set loudness<br/>to one level]
    LV --> CL[Clean copy<br/>16 kHz]
    LV --> N1[Drop to 8 kHz]
    N1 --> N2[Keep 300 to 3400 Hz]
    N2 --> N3[A-law, 8 bits<br/>and back]
    N3 --> PH[Phone copy<br/>16 kHz file]
    CL --> M[Speech model]
    PH --> M
    M --> T[Text]
    T --> AL[Line up with<br/>what was said]
    AL --> SCO[Mark each detail]
```

### 4.1 Recordings

The public set is [SLR83](https://www.openslr.org/83/): people from the UK and Ireland reading sentences, licence CC BY-SA 4.0. Counts below come from its own index.

| Region | Recordings | Speakers | Names in message-style lines | Enough to compare? |
|---|---:|---:|---:|---|
| Southern England | 8,492 | 57 | 171 | Yes |
| Wales | 2,849 | 19 | 152 | Yes |
| Northern England | 2,847 | 19 | 62 | Yes |
| Scotland | 2,543 | 17 | 122 | Yes |
| Midlands | 696 | 5 | 15 | No, show only |
| Ireland | 450 | 3 | 31 | No, show only |
| **Total** | **17,877** | **120** | **553** | |

It suits this project well because many lines sound like phone tasks: "You have a message from Catherine", "Call Callie Murray", "Add an appointment on the eighteenth of April". It has no postcodes or dates of birth, and only 28 full names, which is why step 4 exists.

### 4.2 Labels

One row per detail in `annotations/details.csv`: the sentence, the type, the value. Labelling is **by sentence**, not by recording: the whole set has only 2,722 different sentences, so one label covers everyone who read it. The labels cover all 120 speakers: 1,618 details.

Names are labelled only in everyday sentences: calls, messages, people meeting. Names in film, story and history sentences (Rowan Atkinson, Bart Simpson) are left out. Models know those from text, so they would make the scores look better than a real caller would get.

### 4.3 Phone line simulator

| Stage | Why |
|---|---|
| Set loudness to one level (-26 dBFS) | So a quiet speaker is not punished for being quiet |
| Drop to 8,000 samples a second | What a standard phone codec carries |
| Keep 300 to 3,400 Hz | The range a phone line passes. This removes much of what separates "s" from "f" |
| A-law, 8 bits a sample | The G.711 version used in the UK and Europe. North America uses μ-law |
| Back up to 16,000 | Speech models expect it. The lost sound does not come back |

The clean copy gets the same loudness step, so the two copies differ only by the phone line.

Later profiles, same interface: mobile codec, lost packets, background noise.

### 4.4 Speech models

Each model is one small class with one job: audio in, text out. Three very different ones have run so far:

| Model | What it is | How it runs |
|---|---|---|
| Whisper large v3 turbo | An open speech model | PyTorch, on the Mac's graphics chip |
| Apple Speech | The recogniser built into macOS | A small Swift program |
| Gemma 4 12B | A language model that can also listen | Ollama |

Next in line are Parakeet 0.6B, Qwen3-ASR 1.7B and others that fit in memory, then paid services using their free credit.

Every model is pinned to an exact version, runs in English mode, and takes its most likely answer (no randomness), so a rerun gives the same text. Apple's model comes with macOS and cannot be pinned, so its run records the macOS build instead.

**Every model also gets a "seen it before?" check.** The public set's transcripts have no full stops or commas. If a model leaves punctuation out on the original recordings, but not when a computer voice reads the same sentences, it has probably learned this dataset's style during training. Its scores are then a best case, not a fair test.

### 4.5 Run folder

```
runs/pilot-midlands-female-whisper-turbo/
  config.json        what was run: data, model version, sound conditions, package versions
  predictions.jsonl  one line per clip per condition: what was said, what was heard, seconds taken
  details.jsonl      one line per detail: expected, heard, mark
  summary.json       the totals behind the table, plus the style check
  control.jsonl      the same sentences read by computer voices (seen-before check)
  seen_before.json   the result of that check
```

Hearing and scoring are separate commands. Scoring rules will change often, and rescoring takes seconds because nothing is transcribed again.

### 4.6 Step 1 is finished when

- [ ] All 11 archives are downloaded and labelled (all are labelled, 1 is downloaded)
- [ ] At least 5 models are run on clean and phone audio, each with its seen-before check (3 have run, 2 have the check)
- [ ] 10 people have recorded about 20 new lines each (with the consent steps in section 7), and every model is run on those too
- [ ] A second person has checked the same-sound list
- [x] The table shows a 95% range for every number
- [ ] Someone else can clone the repo and get the same table
- [x] The README leads with one clear finding

### 4.7 What the first runs changed

The first runs used 246 clips from 2 Midlands speakers, with 85 details to get right. That is too few to say anything about accents or to rank a model, but it changed this design in four ways:

1. **The same score can hide a different risk.** On clean audio Whisper and Gemma both got 73 of 85 right. Whisper's other 12 were 10 same-sound spellings and 2 mishearings. Gemma's were 2 and 10, and 4 of its mishearings were other real places, such as Perth for Bath. A confident wrong answer is the dangerous kind, so the report always shows the split.
2. **Spelling was a bigger problem for Whisper than hearing.** Robyn became Robin and Leyton became Leighton. An agent that searches for the exact spelling would miss those people, even though the model heard them correctly.
3. **Whisper has probably met this dataset, or one very like it, before.** On the original audio, 3 of 246 answers ended with punctuation. When computer voices read 60 of the same sentences, 60 of 60 did. It did not copy the dataset's typing mistakes, so this is a strong hint and not proof. New recordings moved from step 4 into step 1.
4. **The scorer had a bug.** It blamed Banstead for a mistake in the next word, Carshalton. Reading every wrong answer by hand found it, and it is now a test.

---

## 5. Step 2: build the agent

```mermaid
sequenceDiagram
    participant C as Caller simulator
    participant L as LiveKit room
    participant E as Ears (VAD, turn detector, speech model)
    participant B as Brain (language model)
    participant T as Tools and diary
    participant V as Voice (text to speech)
    C->>L: "Hi, it's Callie Murray, can I book for the eighteenth?"
    L->>E: phone quality audio
    E->>E: is anyone speaking? have they finished?
    E->>B: text of what was heard
    B->>V: "And your date of birth?"
    V->>L: audio
    L->>C: agent speaks
    Note over C,V: one question at a time, until there are two details
    B->>T: find_person(name, date of birth)
    T-->>B: the one person who fits best
    B->>T: book(person, slot)
    T->>V: somebody else would also fit, so "Let me check. Callie Murray, born..."
    C->>L: "Yes, that's right."
    B->>T: book(person, slot)
    T-->>B: booked, reference 1042
    B->>T: end_call(booked)
    T->>V: closing sentence, straight from the diary
    Note over C,T: the call ends, then the judge compares the diary with the caller's card
```

### 5.1 Parts

| Part | Choice | Why |
|---|---|---|
| Call transport | A private LiveKit server that starts and stops with the run | Free, open source, and the same kind of room a real phone line would be connected to |
| Is someone speaking? | Silero VAD, run locally | Small, runs on the processor |
| Have they finished? | LiveKit's turn detector model, run locally | Silence alone cuts people off mid-postcode |
| Ears | Whisper large v3 turbo | The fewest mishearings in step 1 so far. Any model from step 1 can take its place |
| Brain | Gemma 4 12B through Ollama | Supports tool calls, free, and cannot change without warning |
| Voice | The Mac's own voice | Nothing to download. The caller reads the agent's words, so the voice cannot change an outcome |
| Diary | SQLite | One file, and a booking is a real transaction |

Whisper does not stream, so LiveKit's `StreamAdapter` waits for the VAD to say the caller has finished, then sends the whole phrase. That adds delay. How much a streaming model would save is one of the next changes to try in step 3.

### 5.2 Tools the agent can call

| Tool | Returns |
|---|---|
| `find_person(first_name, last_name, date_of_birth, postcode)` | The one person who fits best, or what to ask next. Never a list of other people |
| `list_slots(day)` | Free slots |
| `book(person_id, slot_id)` | A booking reference, or what has to happen first |
| `end_call(result)` | Nothing. Code speaks the closing sentence for that result, and records it |

**The rules live in these tools and not in the prompt.** A prompt is a request, and code is a rule. `book` accepts only a person and a slot that the other tools have just returned, because a number the model makes up could belong to a real person. Nothing unsure is booked without a clear yes.

`end_call` matters. Code speaks the closing sentence, not the language model, so we always know what the caller was **told** and can compare it with what the diary **shows**.

### 5.3 The fake diary has near twins

Every caller has a neighbour who is easy to confuse with them. Without near twins a wrong booking is almost impossible, and the test would look much easier than real life. There are 50 pairs of four kinds:

| Kind | Pairs | Example |
|---|---:|---|
| Same sound, other spelling | 18 | Catherine Reid, born 12 March 1985, and Katherine Reed, born 13 March 1985 |
| One sound apart | 12 | Two different names that a phone line can blur into one |
| Same name, other birthday | 12 | David Evans, born 13 June 1958, and David Evans, born 30 June 1958 |
| Brothers and sisters | 8 | Mia and Nia Barton, with one birthday and one postcode between them |

### 5.4 The caller simulator uses real voices

Each volunteer (step 4) records a set of short clips: name, name spelled out, date of birth, postcode, "yes", "no, that's not right". When the agent asks for something, the simulator plays the matching clip. This keeps real human voices while the conversation still goes different ways.

The caller can only object to a difference they could hear. Read "Katherine Reed" to Catherine Reid and she says yes, because out loud it is her name.

Until those recordings exist, computer voices test the plumbing only. Their scores are never published.

### 5.5 The judge

After each call, plain code compares three things: the caller's card (who should be booked), the diary (who was booked) and `end_call` (what the caller was told). The result is one of the five outcomes in 3.2. No AI judge is involved, so there is nothing to argue with.

The language model could still say "you're booked" too early, in the middle of a call. Everything it says is saved, and a phrase check flags those calls for a person to read.

### 5.6 Testing the rules without a voice

Real ears make random mistakes, so two runs can differ by luck. To compare versions fairly we also break the hearing on purpose. In every typed call one detail, the name or the birthday, is always written down as the twin's, however often the agent asks. This is called **fault injection**.

The language model can be swapped for a **stand-in** made of plain rules that follows every instruction. That separates two questions: what a rule is worth, and how well a real model follows it. These runs may be published, always with the words "not a score for real calls".

### 5.7 Step 2 is finished when

- [x] 50 calls run from start to finish with nobody touching the keyboard (typed)
- [ ] The same 50 run as live calls, with sound in both directions (4 have, as rehearsals)
- [x] Every call has one of the five outcomes, with its audio and tool calls saved
- [ ] The response gap is reported (middle and slowest 5%)
- [x] The first version is deliberately simple: exact name match, no read-back. Its failures are the baseline for step 3

---

## 6. Step 3: improve it, one change at a time

Each version keeps every rule of the one before and adds one. All of them take the same 50 calls, with one misheard detail in each.

| Version | What it adds | Right | Nobody | Wrong person |
|---|---|---:|---:|---:|
| 1 | The name must be spelled the same | 0 | 12 | 38 |
| 2 | Search by sound | 0 | 12 | 38 |
| 3 | The date of birth must match | 30 | 0 | 20 |
| 4 | Read the details back when somebody else would also fit | 30 | 20 | 0 |
| 5 | Never offer the same person again after a no | 38 | 12 | 0 |
| 6 | If that is not enough, ask for the postcode | 50 | 0 | 0 |
| 7 | Code reads the birthday and postcode itself | 50 | 0 | 0 |
| 8 | Code does the reading back and says goodbye itself | 50 | 0 | 0 |

Versions 7 and 8 guard against the language model's own slips, which plain rules never make. Both came from watching Gemma: it dropped a character from a postcode, and it told a caller "You're booked in" when nothing was.

**Then take each rule away.** What a rule seems to be worth depends on its place in the queue, so the last version is also run without each rule, against every mix of misheard details (`ukcb rules`). Only the read-back keeps the wrong person out of the diary. It works only if the caller listens. [Step 3 explained](step-3-explained.md) has the table.

**Next changes to try:**

| Change | Why it should help | What could go wrong |
|---|---|---|
| Ask for the postcode before the read-back, when somebody else would also fit | It no longer rests on the caller listening | It gives up when two details disagree, so careful callers lose some bookings too |
| Hint the speech model with likely names | Speech models do better when told what to expect | May "hear" a name from the list that nobody said |
| Fine-tune on British phone speech | Trains on exactly this problem | Learns the test speakers if the split is careless |
| Streaming speech model | Shorter silence before the agent replies | May be less accurate |

**Rules:** change one thing, rerun the same calls, publish it even if it made things worse. No speaker used in training ever appears in the test.

Fine-tuning runs on Kaggle's free GPU time. That is why the code uses PyTorch, which works on both the Mac and Kaggle.

### Step 3 is finished when

- [x] At least 4 changes each have a before and an after on the same calls
- [x] The README says which changes helped and which did not
- [ ] The same table exists with a real language model in charge

---

## 7. Step 4: open it to everyone

```mermaid
flowchart LR
    V[Volunteer] -->|consent, then reads<br/>made-up details| REC[Recording page]
    REC --> PRIV[(Private store)]
    PRIV -->|half| PUB[Public practice set<br/>audio and answers]
    PRIV -->|half| HID[Hidden test set<br/>audio only]
    HID --> TEAM[A company runs<br/>its own model]
    TEAM -->|text file| PR[Pull request]
    PR --> CI[GitHub Actions scores it<br/>against private answers]
    CI --> LB[Leaderboard]
```

- **Volunteers** read from a card with a made-up name, date of birth, postcode and appointment. They speak naturally, as if calling.
- **Consent first:** what is recorded, how it is used, that it will be public, and how to have it deleted. Each person is a random code, and one command removes everything they recorded.
- **Hidden answers:** the text for half the recordings stays private, so nobody can train on the test. Each team gets a limited number of tries.
- **Free hosting:** code on GitHub, audio and leaderboard on Hugging Face.

**What is built.** The recording page (`site/record/`) asks for consent, shows a card, records ten short answers in the volunteer's own words and saves them as one file. It works offline and sends nothing anywhere: the volunteer decides whether to pass the file on. `ukcb people add` checks a file and keeps it. `ukcb people forget` removes a person's sound and every result it touched.

A model does not have to run here either. `ukcb export` hands out the recordings with an empty answer sheet, any program in any language fills it in, and `ukcb mark` marks it by the same rules as everybody else's.

**What is not.** The hidden test set and the leaderboard. Both need volunteers first.

### Step 4 is finished when

- [ ] At least 10 speakers from each of 4 regions have recorded a full set
- [ ] A stranger has submitted a result without help
- [x] Deleting a volunteer has been tested from start to finish (with made-up recordings, in `tests/test_people.py`)

---

## 8. Data model

**Step 1** (files, one JSON object per line):

```
Clip        clip_id, speaker_id, region, text, path, details
Detail      type (name | place | date), value
Prediction  clip_id, speaker_id, region, condition (clean | phone), said, heard, seconds
Mark        clip_id, speaker_id, region, condition, type, expected, heard_as, mark (right | same_sound | wrong)
```

**Step 2** (files again, one JSON object per line):

```
Call   card, kind, caller, voice, outcome, booked, told, claimed_early, turns, seconds, reply_gaps (live only)
Event  card, voice, at_ms, kind (said | spoke | heard | tool_call | tool_result), content
```

`Event` is the full story of a call. If a result looks wrong, those lines say why. `spoke` is what the caller really said and `heard` is what the agent was given, so a mishearing is easy to spot.

**The diary** (SQLite, because a booking needs a transaction). Every call gets a fresh one in memory:

```
person   id, first_name, last_name, date_of_birth, postcode
slot     id, starts_at, person_id (empty until booked)
booking  id, person_id, slot_id, call_id
```

---

## 9. Decision log

| # | Choice | Instead of | Because |
|---|---|---|---|
| 1 | Score details | Word error rate alone | One wrong letter in a surname loses the booking. Three missing "ums" do not. [NatWest's study](https://arxiv.org/abs/2610.06587) found one common shop name was right only 56.3% of the time, which an overall word score hides |
| 2 | Fixed rules do the scoring | An AI judge | Anyone can rerun it and get the same number |
| 3 | Simulate the phone line | Phoning every clip | Free and repeatable. The cost is missing real network faults, listed in the risks |
| 4 | Text files for results | A database | They can be compared, published and read with no server. The diary is the one place that needs a database |
| 5 | PyTorch and Transformers | MLX, which is built for Apple chips | The same code has to run on the Mac, on Kaggle and on a stranger's computer |
| 6 | Separate ears, brain and voice | One speech-to-speech model | Each part can be measured and swapped, and we can see where a mistake began. It is slower |
| 7 | Local language model | A paid one | £0, and it will not change without warning. A paid one can be added later as a comparison |
| 8 | A deliberately simple first agent | Building the clever one first | Without a baseline there is no improvement to show |
| 9 | Near twins in the diary | Random made-up people | Otherwise wrong bookings cannot happen, and the worst failure goes untested |
| 10 | A hand-checked list of same-sounding spellings | An automatic sound code (Metaphone) | We tested it. It treats Leyton and Luton as the same, and Stratford and Stretford. They are different places, so it would have hidden real mistakes |
| 11 | Check every model for signs it has met the test | Trusting a public dataset | The first model left out punctuation exactly as this dataset does, but only on this dataset's own audio |
| 12 | Names scored without the usual text clean-up | The standard English normaliser everywhere | It turns British spellings into American ones, so it would treat Mr Grey and Mr Gray as the same person. It is used only for word error rate |
| 13 | A made-up leisure centre | A clinic or a bank | Nobody can mistake it for a real customer's data, and the lesson is the same |
| 14 | Rules in code | Rules in the prompt | A prompt is a request. Gemma was told to say one sentence exactly, and changed a name in it |
| 15 | Break the hearing on purpose | Only real mishearings | Every version faces exactly the same 50 problems, so a difference is never luck |
| 16 | A stand-in made of plain rules | Always using the language model | It shows what a rule is worth on its own, in seconds, on any computer |
| 17 | One new rule in each version | One big improvement | When a number moves, we know what moved it. Searching by sound was meant to be the big fix and changed nothing on its own |
| 18 | Also take each rule away | Only adding | It showed what searching by sound is for: calls with two misheard details |
| 19 | Read back only when somebody else would also fit | Always, or never | It is annoying when used every time |
| 20 | Only a clear yes counts | Anything that is not a no | "Pardon?" and silence are not agreement |
| 21 | Read out only the details that matched | Reading out what the diary says | Anything else would tell a stranger something new |
| 22 | Everything until the agent speaks again is one answer | One answer for each piece of sound | On a live call "Yes, that's right" arrived in two pieces, and the second one cancelled the first |
| 23 | Computer voices are rehearsals only | Publishing those runs | They are far easier to hear than people, so the numbers would flatter the agent |
| 24 | A sound search written from scratch | A library | It is small, British names have their own exceptions, and every line can be explained |
| 25 | Published results are replayed by the tests | Trusting the files | If the code changes, a number that no longer comes out the same fails a test |
| 26 | A plain answer sheet for outside models | Asking for the model, or for Python code | A company can keep its model to itself and still be marked by the same rules |
| 27 | The recording page sends nothing | An upload form | No server, no account, and the volunteer keeps control until they pass the file on |

---

## 10. Repo layout

```
README.md             what it is, the main findings, how to run it
docs/                 this file, and one guide for each step
annotations/
  details.csv         what each sentence contains: names, places, dates
  same_sound.csv      spellings that count as the same name
  callers.csv         the 50 callers and their near twins
src/ukcb/
  cli.py              every command
  data.py, fetch.py   recordings, labels and downloads
  phone.py            the phone line simulator
  hear.py             speech models, one class each
  score.py            matching rules
  measure.py          marks a run, and checks whether a model has met the test before
  report.py           totals, ranges and tables
  sheet.py            hands out recordings and marks answers from a model that runs elsewhere
  people.py           volunteers: take in a recording, or forget it
  agent/              the desk and its rules, the diary, the caller, the judge, quick and live calls
  site/               builds the public page
runs/                 every result, kept in the repo
site/                 the built page. Open index.html
tests/                needs no model, no recordings and no network
data/                 audio and models, never committed
```

---

## 11. Testing and repeatability

- **The phone codec** is checked against a second, independent version for every possible input value.
- **The line simulator** is checked with pure tones: 1,000 Hz must survive, 6,000 Hz must vanish.
- **Scoring rules** are checked with hand-written cases, including ones that must fail.
- **Published answers are marked again** in every test run, and all 800 published calls are played again and compared word for word.
- **The agent is attacked.** There are stand-ins that lie, miscopy and will not read the details back, 300 invented callers, and every mix of the twin's details.
- **The page is built again** and has to match the one in the repo, byte for byte.
- **Models and packages** are pinned to exact versions, and each run records them.
- **Every wrong answer in a new run is read by a person** before any number is published. Scoring bugs look exactly like model mistakes.

---

## 12. Risks and limits

| Risk | What we do about it |
|---|---|
| Models may have been trained on this public set, so scores look too good. The first model we tried shows signs of it | Run the seen-before check on every model, say so beside the numbers, and test on new recordings |
| Reading aloud is easier to hear than real speech | Step 4 asks people to talk naturally |
| Few surnames, no postcodes or dates of birth in the public set | Step 4 records them |
| The line is simulated. The UK's copper network also closes on 31 January 2027 | That changes the wires, not automatically the codec. We assume G.711 on the business side and must confirm it with a real call before calling it typical |
| Irish and Midlands groups are too small to compare | Shown, never ranked |
| The agent's rules were written while reading the 50 calls | 300 invented callers, and every mix of mistakes, are run as well |
| The read-back only works on a caller who listens | Measured and reported. The next version should not depend on it |
| Some paid services may limit publishing test results | Read each service's terms before naming it. Open models come first |
| The public set's licence is share-alike | Credit it, and release any audio made from it under the same licence |
| Volunteers' voices are personal data | Written consent, made-up details, deletion on request |

---

## 13. Build order

| | Work | Why then |
|---|---|---|
| Done | Step 1 on one small set, with three models | Proves the whole path works before downloading 7 GB |
| Done | The agent, the judge and eight versions, on typed calls | Rules can be tested before anybody has recorded anything |
| Next | The same 50 calls with a real language model, then live | Shows what the model adds to the mistakes |
| Next | Step 1 on the full set with 5 models, plus new recordings from 10 people | The first numbers that can say something about real callers |
| Then | A first real phone call | Checks the simulated line |
| Alongside | Keep collecting recordings for step 4 | People take longer than code |

---

## 14. Fair questions

| Question | Short answer |
|---|---|
| Why not just use word error rate? | It treats every word the same. A booking depends on three or four of them |
| Why A-law? | It is the G.711 version used in the UK. μ-law is North American |
| How do you know a model had not seen this data? | We test it. Whisper probably had, so its scores are a best case and wait for new recordings |
| How does the agent know the caller has finished? | A voice detector hears silence, then a turn detector judges whether the sentence sounds complete |
| Why not a speech-to-speech model? | We could not see where a mistake began |
| What is the worst failure? | Booking the wrong person. It is why the diary has near twins |
| How do you know a change helped? | Same calls, one change. Then the same change taken away again |
| Did the agent just learn the 50 callers? | They were in front of us while the rules were written, so 300 invented callers are run too |
| How do you stop people gaming a public test? | The answers are hidden and tries are limited |

Longer answers are in the three guides beside this file.
