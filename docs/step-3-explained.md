# Step 3 explained

Step 2 built an agent and a way to judge it. Step 3 makes the agent better, one rule at a time, and measures each rule on the same calls. This guide goes through the eight versions, what each rule was worth, what it cost and where the agent still fails.

---

## 1. How the experiment works

- **One change at a time.** Each version keeps every rule of the one before it and adds one. When a number moves, we know what moved it.
- **The same 50 callers every time.** They phone every version, and each finds the diary exactly as the last one did.
- **The same mistake every time.** In each call one detail is misheard as the twin's: the name, or the birthday when the two share a name. It is misheard again however often the agent asks.
- **Plain rules in place of the language model.** They follow every instruction, so the result shows what the rule is worth and not how well a model behaves.

| | Version | Right | Nobody booked | Wrong person | Times the caller speaks |
|---|---|---:|---:|---:|---:|
| 1 | The name must be spelled the same | 0 | 12 | 38 | 2.0 |
| 2 | Search by sound | 0 | 12 | 38 | 2.0 |
| 3 | The date of birth must match | 30 | 0 | 20 | 3.0 |
| 4 | Read the details back when somebody else would also fit | 30 | 20 | 0 | 4.8 |
| 5 | Never offer the same person again after a no | 38 | 12 | 0 | 4.4 |
| 6 | If that is not enough, ask for the postcode | 50 | 0 | 0 | 4.6 |
| 7 | Code reads the birthday and postcode itself | 50 | 0 | 0 | 4.6 |
| 8 | Code does the reading back and says goodbye itself | 50 | 0 | 0 | 4.6 |

> **Why not change everything at once and measure the end?**
>
> I would know that it got better, and not why. Version 2 is the proof: it sounded like the obvious fix, and on its own it did nothing.

---

## 2. What each rule did, and why

### 1. The name must be spelled the same

The simple version, on purpose. Catherine Reid is written down as Katherine Reed. There is a Katherine Reed, so she gets the booking. Nothing in the call looks unsure.

The 12 callers who share a name with their twin come off better: two people match, the agent cannot choose, and it says so.

### 2. Search by sound

Names are turned into rough sounds before they are compared, so Reid, Reed and Read all match. This was the change we expected to help most.

**It changed nothing.** Both twins now match, and the one whose spelling fits exactly still wins. Finding more people is only useful once there is a way to choose between them. The rule earns its place later, and section 3 shows how.

### 3. The date of birth must match

Now two details must agree. Catherine's birthday was heard correctly, so the sound of the name and the birthday both point to her. That fixes all 30 callers whose twin has another name and another birthday.

**It also made 12 calls worse.** David Evans, born 13 June, has a twin with the same name, born 30 June. When "thirteenth" is heard as "thirtieth", both details point at the wrong man. Before, the agent knew it could not tell them apart. Now it is sure, and wrong. A second check helps only when the second detail is heard correctly.

### 4. Read the details back when somebody else would also fit

"Let me check. David Evans, born the thirtieth of June. Is that right?" David says no. Every wrong booking stops here.

But the agent asks again, hears the same wrong date, finds the same wrong man, and in the end gives up. Twenty callers ring off with nothing. That is a better failure, because they know and can try again, but it is still a failure.

It only reads back when it needs to. If nobody else would fit, it books straight away.

### 5. Never offer the same person again after a no

A no is information. If it is not Nia Barton, and the only other person who fits is Mia Barton, then it is Mia. The agent offers her and she says yes. This rescues the 8 brothers and sisters, and it makes calls shorter as well.

### 6. If that is not enough, ask for the postcode

When a no leaves nobody who fits, the agent asks for a third detail, and any two of the three will do. David's name and postcode agree, so one misheard birthday stops mattering.

It also asks when two names sound the same **and** the two people share a birthday. Read either name out and both would say yes, so nothing the caller can hear tells them apart. We found that gap by attacking our own agent: without this check, the twin was booked in 14 of 18 such calls.

### 7. Code reads the birthday and postcode itself

The first six rules are about mishearing. The last two are about the language model.

Gemma heard "S A 1 1, 3 T W" correctly and passed it on as `SA1 1TW`. One lost character, and nobody was found. So the desk now looks for the birthday and the postcode in what the caller actually said. The model has nothing to copy, so it cannot copy it wrongly.

### 8. Code does the reading back and says goodbye itself

The first two live calls both went wrong. In one, Gemma was told to read the details back again and tried to book nine times in a row instead, without a word to the caller. In the other it said "You're booked in" when nothing was booked. Now code says both sentences, and takes the goodbye from the diary.

Rules 7 and 8 make no difference in the table, because the plain rules never make these mistakes. The tests show what they are for:

| If the model... | Version 7 | Version 8 |
|---|---|---|
| says "booked" when nothing is | The caller is told a lie | The caller is told that nothing is booked |
| will not read the details back | Nobody is booked | The right person is booked |

---

## 3. Take one rule away

Adding rules one at a time has a weakness. What a rule seems to be worth depends on its place in the queue. So we also did the opposite: start from the last version, take one rule out, and see what falls. This is called an **ablation**.

We also stopped choosing the mistakes by hand. Each of the three details can be heard right, as the twin's, or as nonsense. Every caller rings with every mix, which makes 1,072 calls to each agent. Then the calls with one mistake are made again by a caller who does not listen and says yes to everything.

| Taken away | Right, one detail misheard | Right, two misheard | Wrong person booked | Wrong person, if they always say yes |
|---|---:|---:|---:|---:|
| Nothing | 264 of 272 | 136 of 496 | 0 of 1,072 | 50 of 272 |
| 2. Search by sound | 264 | 0 | 0 | 20 |
| 3. The date of birth | 238 | 330 | 0 | 50 |
| 4. The read-back | 214 | 90 | **354** | 50 |
| 5. Remembering a no | 214 | 90 | 0 | 50 |
| 6. The postcode | 130 | 68 | 0 | 50 |
| 7 or 8. Code speaking for the model | 264 | 136 | 0 | 50 |

Four things to take from it:

- **Only the read-back keeps the wrong person out.** Every other rule turns "nobody booked" into "right booking".
- **The read-back is only as good as the caller.** If they say yes to everything, the last version books 50 of 272 calls wrongly. With no read-back at all it is also 50. This is the biggest weakness left.
- **Searching by sound matters when two details go wrong.** With one mistake the other two details find the caller anyway. With two, all 136 bookings needed it. It has a price: it lets more people match, so a caller who does not listen is booked wrongly more often, 50 times and not 20.
- **The date of birth rule is a close call.** Without it, one matching detail and a yes are enough. That saves far more calls with two mistakes, and it is one question shorter. We keep it because single mistakes are the common ones. If one detail in twenty is misheard, a call with one mistake is 19 times as likely as a call with two.

> **Which one rule would you keep if you could only have one?**
>
> The read-back, but it cannot work alone. With only the name to read out, Catherine Reid says yes to "Katherine Reed", because they sound the same. On its own it still booked 14 of the 50 callers wrongly. It needs a second detail beside the name.

> **Were you wrong about anything?**
>
> Twice. I expected searching by sound to be the big fix, and on its own it did nothing. Then I thought it was useless, because I had only tried one mistake at a time. Trying every mix showed what it was for.

---

## 4. What it costs

The caller speaks 2.0 times in the first version and 4.6 times in the last. Some of that is one more question. The rest is the check at the end.

That is the real trade. Every extra question catches mistakes and annoys people. So the agent reads back only when somebody else would also fit, and asks for the postcode only when it has to.

---

## 5. Did we just learn the 50 callers?

The rules were written while looking at these 50 calls, so doing well on them proves little. That is called **overfitting**: learning the examples and not the problem. So we made 300 new callers by mixing names, birthdays and postcodes at random. The tests run them through the last version every time.

| 300 new callers | Right | Nobody booked | Wrong person |
|---|---:|---:|---:|
| Version 1 | 0 | 250 | 50 |
| Version 3 | 189 | 0 | 111 |
| Version 4 | 189 | 111 | 0 |
| Version 5 | 238 | 62 | 0 |
| Version 6 and version 8 | 300 | 0 | 0 |

The pattern is the same. Version 1 looks safer here only because many of the 300 share a name, so it often finds two matches and gives up.

These callers still come from the same kind of trap, with one mistake each. They are a fair check of the rules and not a stand-in for real people.

---

## 6. Where it still fails

**A caller who does not listen.** See section 3. The check at the end is worth as much as the caller's attention, and we do not know how much that is.

**Most calls with two wrong details.** The 136 that end well are the ones where the misheard name still sounds like the right one. In the others only one detail is left, and one is never enough, so nobody is booked.

**A brother or sister whose name is lost.** They share a birthday and a postcode. If the name is misheard as nonsense, nothing is left to tell them apart, and the agent says so. Those are the 8 calls missing from 264 of 272.

**What we have not tested:**

- Real voices. Real mistakes are messier than "the twin's name every time".
- A real language model on all 50 calls. That is the next run.

> **How would this work in a real clinic or a bank?**
>
> The shape carries over: search widely, need two details, read back only when unsure, and keep the rules in code. The details do not. Banks have their own rules on proving who somebody is, and this agent only finds a record. It does not prove identity.

---

## 7. What is said out loud, and what is kept private

A read-back can give things away. If the agent finds somebody by birthday and postcode and then says their name, it has told a stranger who lives there.

So it reads back only the details that matched. If the birthday did not match, it says "David Evans, postcode S A 1 1, 3 T W" and does not mention that the birthday was different. If the name did not match, it does not say the name.

One small gap is left. A name matches when it *sounds* close. So after "not Nia Barton", the agent may say "Mia Barton", which the caller had not said in so many words.

> **What did you do about privacy?**
>
> The agent reads out only what matched, and it never explains why something did not. There is a test for each case.

---

## 8. Try it yourself

1. **See one rule help and hurt.** Open `site/index.html`, choose David Evans and compare versions 2, 3 and 6.
2. **Take a rule away.** Run `uv run ukcb rules`. Before you read the table, say out loud which rule you think matters most.
3. **Fix the biggest weakness.** Write a version 9 that books fewer wrong people when the caller always says yes. One idea: when somebody else would also fit, ask for the postcode before the read-back and not after a no. Add it to `RULES` in `desk.py` and run `uv run ukcb rules`. There is a real trade-off here, so look at both sides. How many wrong bookings does it stop, and how many right ones does it cost?
4. **Explain out loud,** in under a minute, why version 3 made 12 calls worse.
