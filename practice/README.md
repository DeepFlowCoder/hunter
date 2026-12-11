# Interview practice agent

An unlimited, structured interview-practice coach. Instead of sharing recordings
(voice data, employers, personal history — legally sensitive), this gives you
the *generator*: a voice agent that drills you on the STAR method from
`../templates/story.md`.

## What's here

| File | What it is |
|---|---|
| `agent-prompt.md` | The system prompt — the agent's interviewer persona and feedback loop |
| `questions.md` | A behavioral question bank, by category |
| `feedback-rubric.md` | How the agent scores each answer |

## Setup (ElevenLabs Conversational AI)

1. Create a **Conversational AI** agent in ElevenLabs.
2. Paste `agent-prompt.md` into the **System prompt** field.
3. Set the **First message** to: *"Hi — I'm your interview coach. What role are
   you targeting?"*
4. Pick a **voice** (a neutral, calm one — never clone a real person's voice).
5. Set the language to match yours.
6. Optionally add `questions.md` as a **Knowledge base** so the agent draws from
   the bank.

## Use

Run a mock interview, then a second one. The feedback after each answer is the
whole point: STAR, numbers, ownership, length. Re-read `feedback-rubric.md`
first so you know what you're being scored on.

## Privacy

The conversation audio is processed by ElevenLabs under their Terms of Service.
Treat it as practice only: don't say real names, employers, or anything
sensitive. Nothing here is stored by this repo.
