# Step 1 explained

How each part works, why it is there, and the questions people fairly ask about it. Follow one real recording all the way through.

**What was said:** "Robyn and Maddie saw Danny and Alisha in Oldbury"

| | What Whisper wrote |
|---|---|
| Clean audio | Robin and Maddy saw Danny and Alicia in Oldbury |
| Phone audio | robin and maddie saw danny and **delicia** in oldbury |

Listen to both before reading on. This saves the two copies and prints the commands that play them:

```bash
uv run ukcb sample midlands_english_female mif_03397_01211456093
```

---

## 1. The phone line (`phone.py`)

Sound is a wave. A computer stores it by measuring the wave many times a second.

- **Studio recording:** 48,000 measurements a second.
- **Phone codec:** 8,000 a second. That can only hold sounds up to 4,000 Hz, which is half the rate. This limit is called the **Nyquist frequency**.
- **Speech models:** want 16,000 a second.

Much of what separates "s", "f" and "th" sits above 4,000 Hz. The phone removes it, and no later step can bring it back. That is why people say "F for Freddie" on the phone.

Then **A-law** stores each measurement in 8 bits instead of 16. It uses small steps for quiet sounds and big steps for loud ones, much as our ears do. The UK and Europe use A-law. North America uses a close cousin, μ-law.

**How we know it is right:** the test compares our A-law with a second, independent version for all 65,536 possible values. A 6,000 Hz tone must also vanish.

> **Why resample back up to 16,000 if the sound is already lost?**
>
> The model expects that rate. Feed it 8,000 and the speech plays at double speed as far as it can tell.

---

## 2. The speech models (`hear.py`)

There are three, from three different families, so a result is not just one company's habit.

| Model | What it is | Where it runs |
|---|---|---|
| Whisper large v3 turbo | An open model built only to turn speech into text | PyTorch, on the Mac's graphics cores |
| Apple Speech, en-GB | The recogniser built into macOS 26 | On the Mac, through a small Swift helper |
| Gemma 4 12B | A language model that can also listen | Ollama |

Each one is a small class with a single job: sound in, text out. Adding a fourth means writing one more. A model that runs somewhere else needs no code here at all: `ukcb export` saves the sound with an empty answer sheet, and `ukcb mark` marks the sheet when it comes back.

Before Whisper hears anything, a fixed calculation turns the sound into a picture of which pitches are present over time (a **spectrogram**). Then the model works in two halves:

1. **Encoder:** turns that picture into numbers that describe what is being said.
2. **Decoder:** writes the text one piece at a time, always looking back at those numbers and at what it has written so far.

The second half behaves like a language model. That is why it wrote "Delicia": a name it knows, close to the damaged sound. It guesses something sensible rather than admitting it is unsure. **This is the most dangerous habit for a booking agent, because the guess looks like a normal answer.**

Gemma goes further that way, because it is a language model first. It wrote Perth for Bath and South Kensington for South Kenton: real places, neatly spelled, and wrong. On clean audio both models got 73 of 85 details right, but only 2 of Whisper's other answers were misheard and 10 of Gemma's were.

We switch off randomness, so the same audio always gives the same text.

> **What does "turbo" mean?**
>
> It is large v3 with a much smaller decoder, 4 layers instead of 32. Writing the text becomes far quicker for a small loss in accuracy.

---

## 3. Marking the answers (`score.py`)

**Lining up.** We match the two sentences word by word with the fewest changes (this is **edit distance**). Then we can ask: what did the model write in the place where "Alisha" was said?

**Three marks:**

| Said | Heard | Mark | Why |
|---|---|---|---|
| Danny | danny | Right | Same letters |
| Robyn | robin | Same sound | A person who heard it correctly could write it this way |
| Alisha | delicia | Misheard | A different name |

**The rule we threw away.** The textbook method for "same sound" is a sound code called Metaphone. We tested it on 51 pairs first. It said Leyton and Luton are the same, and Stratford and Stretford. Those are real, different places. So we use a short list checked by hand.

**The weakness in that list.** Most of its place spellings were added after reading the answers. That cannot change the "right" count, but it does move answers from "misheard" to "same sound". Say this before someone else does. A second person still has to check it. `ukcb review` shows them each pair, asks yes or no, and never says which model wrote it.

**A bug worth remembering.** The first scorer blamed Banstead for a mistake in the next word, Carshalton. Reading every wrong answer by hand found it, and it is now a test. Scoring bugs look exactly like model mistakes.

**Why not just word error rate?** Whisper's was 2.1% on clean audio, which sounds excellent. Yet 12 of the 85 details that matter were not written correctly. Word error rate hides that because it counts "the" and "Alisha" as equally important.

> **Why not let an AI judge the answers?**
>
> Fixed rules give everyone the same number, cost nothing and can be checked.

---

## 4. How sure are we? (`report.py`)

73 of 85 is 86%. With so few examples, the true figure could sit anywhere from **77% to 92%**. That is the 95% range.

Even that range is too narrow here. It treats 85 details as 85 separate pieces of evidence, but they come from only **2 people**. If one of them speaks very clearly, everything looks better. With the full set we will pick people at random, not clips, to work out the range.

> **Is phone audio worse than clean?**
>
> All three models did a little worse on the phone copy: 1, 3 and 4 fewer right. But for Whisper the line broke 2 answers and fixed 1, which is noise, and 2 speakers cannot settle it.

> **So which model is best?**
>
> I list them by name and rank nothing, because the rule is at least 10 speakers. What I can say is that the same score hid two very different kinds of mistake.

---

## 5. Has the model seen the answers? (`ukcb seen`)

On the clean recordings Whisper left out full stops. It normally adds them, and the dataset's own transcripts have none. That looked suspicious, so we tested it. Computer voices read 60 of the same sentences, and both models heard both versions.

| Who is speaking | Audio | Whisper: ends with punctuation | Apple Speech |
|---|---|---:|---:|
| Real recordings | clean | 1 of 60 | 59 of 60 |
| Real recordings | phone | 46 of 60 | 60 of 60 |
| Computer voices, same sentences | clean | 60 of 60 | 59 of 60 |
| Computer voices, same sentences | phone | 60 of 60 | 59 of 60 |

Whisper uses the dataset's style only on the dataset's own studio sound. The likely reason is that these recordings, or very similar ones, were in its training data. Apple Speech behaves the same everywhere, so it shows no sign of that.

**What we cannot claim:** that it memorised the answers. The dataset has typing mistakes ("polint" for "point"), and the model did not copy them.

**What we do about it:** call these scores a best case, and record new voices.

> **What is data contamination?**
>
> Testing a model on material it was trained on. The score measures memory as well as skill.

---

## 6. Try it yourself

Do these in order. Each takes the understanding from "I read it" to "I can explain it".

1. **Listen** to the two copies above. Write down what you hear for "Alisha" before looking.
2. **Break it.** In `phone.py`, change `3400` to `2000`. Predict what will happen, then run `ukcb hear` with a new `--run` name and `ukcb score` it.
3. **Watch a test fail.** Change `0x55` to `0x54` in `alaw_encode` and run `uv run pytest`. Read the failure, then undo it.
4. **Add a new kind of bad line.** Write `patchy(x, rate)` that silences a random 3% of 20 ms chunks, and add it to `CONDITIONS`.
5. **Run the seen-before check yourself:** `uv run ukcb seen pilot-midlands-female-whisper-turbo`. Then you can truthfully say you tested it.
6. **Explain out loud,** in under a minute, why 2.1% word error rate and 12 wrong details are both true.
