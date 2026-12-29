# Reading messages out (TTS)

**Status (29 December 2026): V0 to V3 are built on `codex/read-aloud`. Jack picked Kokoro's George. V4, OBS and a real
stream, is next.** Jack asked for resub messages, bits, Super Chats, Ko-fi tips and the
like to be read out on stream. It builds on the [alerts and their queue](08-audience-and-chat-bingo.md#alerts-on-stream-built-27-december-2026).

## What a viewer gets
The card comes in with its blade and synth sound, then a voice reads the name and the message: "Ann says: seven months, still
can't aim." The card stays up until the voice has finished. With no message, nothing is said.

| Event | Message before | Now |
|---|---|---|
| Twitch resub | On the card | Read out |
| Twitch bits | Dropped | On the card and read out, from a number of bits Jack sets. "Cheer100" and emotes are taken out |
| YouTube Super Chat | Dropped | On the card and read out |
| YouTube member milestone | Dropped | On the card and read out |
| Ko-fi tip, first monthly payment | On the card if public | Read out if public |
| Ko-fi shop order or commission, private payment | Never shown | Never shown or read: it can hold somebody's details |
| Follow, new sub, gift, raid, prediction | None | Nothing to read |

Streamer.bot's docs list the message for resubs and bits (`text`) and for Super Chats and milestones (`message`). Its Ko-fi page
has no field list, so that one needs a real test tip. Amounts of money are never said. A Ko-fi tip's, Super Chat's or Super Sticker's is shown.

## Keeping it safe
A voice is worse than a card: Jack can't unhear it, and it goes out while he's playing. A Twitch partner was
[suspended for 24 hours](https://reclaimthenet.org/twitch-suspends-alfie) in the past over a donation read out while he was
away from his PC. No word filter catches everything, so there are several layers:

1. **Word list.** On Jack's computer in `data/live/`, never in this public repo. Slurs, not swearing: Jack is fine with that (29
   December). It ignores case, accents, l33t spelling, look-alike letters, and spaces or dots between letters. A message that trips
   it is held: the person still gets their card, without the message.
   `word` matches it and its plural, `word*` anything starting with it, `*word*` anywhere. Jack edits it on the Alerts tab, in a
   section that starts closed ("Banned words"). A name with a listed word is shown and said as "Someone", and is left out of the side
   panel's thank-yous. Chat with one, in the name or the message, stays off the side panel. Twitch's and YouTube's own chat don't change.
   No list catches everything: a new spelling gets through until Jack adds it.
2. **Held messages** are marked in the queue. Jack can allow one.
3. **Ask me first.** A switch that holds every message until Jack allows it. Off since 29 December, at his word. With it on, the card
   waits too, and the others go past it. After 5 minutes it goes out without the message, which can still be shown from Recent.
4. **Skip** cuts the voice off at once, from the dashboard or a new hotkey that works in battle.
5. **Never while Jack's away.** Nothing is read on Starting soon, Be right back or Stream ending. Those messages wait until he's back, except
   on Stream ending, where the card shows and nothing is said. His own test alerts can still be heard.
6. **Moderators count.** If someone is banned or timed out, or their message is deleted, their waiting alert loses its message.
   The app already gets these events for the chat box.
7. **Tidying.** No links (as now). Emoji and long runs of one letter are left out. 160 characters at most, about 12 seconds.

## Which voice
| | Sound | Cost | Where the message goes |
|---|---|---|---|
| **Kokoro** (recommended to try first) | Natural. 4 male and 4 female British voices | Free. About 120 to 350 MB, once | Stays on this PC |
| **Windows voices** | Clearly a robot. George, Hazel and Susan are already installed | Free | Stays on this PC |
| **Azure** | Natural, wide choice | 500,000 characters free a month | Microsoft |
| **ElevenLabs** | The most expressive | From $6 a month. The free plan has no commercial licence | ElevenLabs |

- **Start with Kokoro, with Windows George as the fallback.** No bill, no account, works if the internet drops, and no viewer's
  message leaves the PC. It would run on the processor, not the graphics card, so it doesn't compete with the game.
- Kokoro's makers grade their own British voices B- (Emma) down to D, and say very short lines are its weak spot. So **Jack
  listens first**. The deadpan Windows voice may suit the channel better anyway.
- **Measured on Jack's PC**, two processor threads, no game running: Kokoro makes 4 to 5 seconds of speech in about 2, and the
  longest message (11 to 13 seconds) in 5 to 6. So long ones must be made while the alert waits. Windows voices take under 0.1.
- **Australian** (Jack asked): Kokoro has none, nor does Piper. [MeloTTS](https://github.com/myshell-ai/MeloTTS) has one, free and
  MIT-licensed, but needs far more installed (PyTorch and a 208 MB model). Windows has James and Catherine to add in its settings.
- **Speaker.bot**, from Streamer.bot's makers, does all this as its own app. Not used: it doesn't know about our queue, so
  pausing, skipping and card length wouldn't match the voice.

## How it fits the code
- **`live/voice.py`** · Turns text into a WAV and its length. Kokoro, then Windows George, then silence. An error or a 15-second wait
  never holds up a card. Kokoro runs in a process of its own (about 650 MB of memory, below normal priority, two threads), so it
  gives way to the game and can't take the app down with it. The log's `voice` lines say how long each took, never the words.
- **`live/aloud.py`** · The word list, and a message as it's said.
- **Kokoro's files** · `kokoro-v1.0.onnx` and `voices-v1.0.bin` in `data/voice/`, from
  [kokoro-onnx's releases](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0). The `kokoro-onnx` package
  installs on Windows only, so the Studio website doesn't get it.
- **`live/alerts.py`** · Reads the extra messages, cleans and checks them, and asks for the voice of the next three. The length is
  then known before the card shows, and sets how long it's up.
- **Playing it** · The page that already plays the alert's sound (`alert_take`) plays the voice after it, so it's heard once: the
  dashboard for Jack and viewers, or OBS if the dashboard is closed. The audio is served from memory and never saved.
- **Alerts tab** · Ask me first, on/off, fewest bits, volume, the word list, and a box to hear any text. No choice of voice, speed or
  alert: add one if Jack asks.
- **`PRIVACY.md`** · Messages with bits, Super Chats and memberships can appear and be read out. The voice is made on Jack's PC.

## Order of work
| Step | What | Done when |
|---|---|---|
| **V0** | Voice test: the same five lines in each voice. No app changes | Jack picks a voice |
| **V1** | Messages on the bits, Super Chat and milestone cards, the word list, held messages, moderators | Tests pass on real event shapes, and Jack can hold and allow messages |
| **V2** | The voice, in time with the card, and Skip | It's heard once, never cut off, and measured beside the game and mic |
| **V3** | Settings, hotkey and the away rule | Jack controls it in battle without the dashboard |
| **V4** | OBS and a real stream | Jack is happy with it |

V1 comes before the voice on purpose: the safety part should work before anything is said out loud.

## Decisions
Jack picked the voice. The rest are the suggestions, built that way for him to change.

| | Question | Answer |
|---|---|---|
| 1 | Which voice? | Kokoro's George (Jack, 29 December) |
| 2 | Read automatically, or ask first? | Automatic, with the word list (Jack, 29 December) |
| 3 | Fewest bits for a message to be read? | 100. The card shows either way |
| 4 | Say the name too? | Yes: in battle he won't be looking at the card |
| 5 | Which hotkey skips? | Ctrl+Alt+Backspace. Not S: let go of it while reversing and the game might never know. Not F4: a slip closes the game |

## The sites' rules (read 29 December 2026)
- **Twitch** allows it, and holds the streamer responsible for everything on the stream, third parties included. It doesn't suspend
  people acting in good faith to stop abuse ([Community Guidelines](https://safety.twitch.tv/articles/en_US/Knowledge/Community-Guidelines)).
  Its [2018 FAQ](https://blog.twitch.tv/en/2018/03/02/community-guidelines-faq-update-a322c82b8038/) gives a word filter or a delay as
  examples of good faith, and says to turn read-out messages off when away from the PC. Nothing newer was found that changes that.
- **YouTube**'s help pages say nothing about read-out messages, and
  [suggest reading chat aloud](https://support.google.com/youtube/answer/15802717). Breaking its Community Guidelines usually means a
  warning first, then [strikes](https://support.google.com/youtube/answer/2802032): the first stops streams and uploads for a week.
- **So** Ask me first can be off while Jack's at his PC. The app only knows he's away from the full-screen scenes: if he leaves
  without switching to one, he should turn off Read messages out.

## Still to check
- How fast Kokoro is while a game is running, and what it does to the frame rate.
- What Ko-fi's message field is called in a real tip.
- If Jack uses speakers rather than headphones, his mic would pick the voice up.
