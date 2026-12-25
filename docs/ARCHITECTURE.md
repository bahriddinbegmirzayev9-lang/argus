# Architecture

Working name: **Argus** (the watchman of Greek myth). It is set in `web/src/app/product.ts` and, for the server,
in `server/src/argus/chat/prompt.py`.

This describes how Argus is built. What is still a risk is in section 6, and what was tried and what was not is in the
[roadmap](ROADMAP.md).

## 1. The computer it was built on

A laptop with Linux, an integrated graphics unit, a small dedicated one, and 16 GB of memory. What was found there decided
several things.

| Finding | Consequence |
|---|---|
| KDE on **X11** | Desktop control can use `xdotool` (installed) and AT-SPI accessibility. Wayland gets its own adapter later. |
| OpenGL runs on the **integrated** graphics unit | The browser draws the 3D core on the weaker GPU, on a 144 Hz 1920x1080 panel. Quality adapts to measured frame time. |
| Ollama uses the **dedicated one with 4 GB** | A 4B model answers at about 8 to 20 tokens a second. A 30B model runs, but too slowly to talk with. |
| About 6 GiB of memory are free | Small local models only. Models larger than the memory are marked, and never chosen by themselves. |
| System Python is **3.14** | Voice and vision packages often lag behind new releases, so the server has its own Python 3.13 through `uv`. |
| `/dev/video0` present, microphone present | Gestures and voice can be tested on the real hardware. |
| `bubblewrap`, `git` and `systemd-run` installed | Programs that read files and pages from elsewhere run in a sandbox, and so do skills and changes to Argus's own code. |
| Speech models of other programs in the shared cache, three of them for Uzbek | Argus uses them as they are |
| The libraries for speech on the graphics card are missing | Speech is written down on the processor: about 5 times as fast as it is spoken |
| `ffmpeg`, Poppler, Deno and Node installed | Recordings, scans and YouTube work without installing anything |

## 2. Shape of the system

```
 Browser (web/)                                Server (server/, 127.0.0.1:8765)
 ┌───────────────────────────────┐            ┌─────────────────────────────────────────┐
 │ Interface, 14 sections        │   JSON     │ API and the built interface (FastAPI)   │
 │ Assistant state machine       │◄──────────►│  ├─ Runs: answers written in background │
 │ 3D core ◄─ state and sound    │   event    │  ├─ Context: what a model gets to read  │──► DeepSeek
 │ Markdown, formulas, code      │◄─ stream ──│  ├─ Agent: tools behind permissions     │──► Ollama
 │ Steps, plans and questions    │            │  ├─ Memory: what fits a question        │
 │ Hands in front of the camera  │            │  ├─ Library: read, study, test          │
 │ When somebody speaks, and when│            │  ├─ Voice: writes down, reads out       │
 │ they have finished            │            │  ├─ Desktop: screen, mouse, keyboard    │
 └───────────────────────────────┘            │  ├─ Creator Mode, journal, backups      │
                                              │  ├─ Providers: DeepSeek, Ollama         │
                                              │  ├─ Files, links, speech ─► sandbox     │──► the web
                                              │  └─ SQLite with full-text search        │
                                              └─────────────────────────────────────────┘
```

The browser never sees the API key and never talks to a model provider.

```
web/src/
  app/          shell, routes, commands, shortcuts
  design/       tokens, icons, controls
  core3d/       the 3D core: shaders, geometry, quality tiers
  state/        assistant state machine, server and models, settings
  chat/         conversations on screen, drafts, running answers, the event stream
  markdown/     parser for growing text, formulas, code colours
  audio/        the microphone and its level
  voice/        conversations by voice: when a sentence is over, what is said aloud, interrupting
  hands/        how a hand in front of the camera becomes a pointer
  i18n/         en, uz, ru: texts, numbers and dates
  api/          client, and types generated from the server's description
  features/     one folder per section
  testing/      a fake server and helpers. Only tests use them.
server/src/argus/
  api/          the routes
  chat/         runs, context, prompt, what an answer is given besides, language, titles, store
  agent/        tools, permissions, open folders, steps, and how a file was before
  memory/       the memories, which of them fit, learning, contradictions, import and export
  knowledge/    the library: sources, passages, statements, contradictions, tests, and the search in them
  files/        what is in files: documents, books, archives, pictures, recordings, videos
  links/        web pages, sites, GitHub, YouTube
  speech/       which speech models there are, and the program that writes down whole recordings
  voice/        writes down single sentences at once, and turns answers into sound
  desktop/      reads the screen and moves mouse and keyboard, on X11
  hands.py      the model for hands: fetched when the user presses the button, checked, and served to the page
  sandbox.py    runs programs that touch foreign data
  skills/       guides and programs for what is done again and again: versions, tests, trying them
  creator/      Creator Mode, rules, character, commands in plain words, proposals, undo
  workshop/     changes to Argus itself: the copy, the checks, versions
  supervisor.py starts the server, and puts the former version back if a new one does not work
  journal.py    who changed what
  backups.py    copies of everything, and going back to one
  search.py     finds words in Uzbek, Russian and English, however they are spelled
  providers/    the common interface, DeepSeek, Ollama, retries, checked JSON answers
  migrations/   the database schema, step by step
  security.py   who may talk to the server
  key.py        asks for the DeepSeek key
```

## 3. Decisions

### Interface

**The assistant's state is a state machine, and the 3D core only draws it.** Ten states, explicit
transitions, a log of every change. Running answers and the microphone report events; the core decides nothing.

**Colour is information.** Surfaces are graphite. The only saturated colour is `--light`, which follows the
assistant's state, and `--warn`. Nothing is coloured for decoration.

**Nothing on screen is invented.** What is not built says so, a preview says that it is one, and an unknown value
is shown as not measured.

**A Markdown reader for growing text.** While an answer is written, only its last block is read again; finished
blocks are neither parsed nor drawn twice. HTML from a model is shown as text, only web and mail addresses become
links, and pictures from elsewhere are never loaded, because their address can carry data out.

**Without WebGL the core is a flat drawing** in the same place and colour. The same happens if the graphics driver
is lost while Argus runs, until it is back.

**Own Uzbek dates and numbers.** Chrome says that it supports Uzbek but writes "M12 22" for 22 December.

**Own CSS, not Tailwind.** The look depends on layered light and custom material, which is clearer as tokens
plus CSS modules.

### Answers

**An answer belongs to the server, not to the page that asked for it.** Reloading, closing the page or opening
another section does not interrupt it, and several pages can follow one answer. It is saved every 2 seconds, so a
crash loses little; what was running is marked as interrupted at the next start. Limits: 4 answers at a time, one
per conversation, 30 minutes each.

**The event stream is one JSON object per line.** It begins with everything so far, so a page can connect at any
moment, and again after a break. An empty line at least every 5 seconds is a sign of life. After 12 silent seconds
the page takes the connection as broken, says so and connects again.

**Messages form a tree.** Editing a question or answering again adds a version beside the old one. Nothing is
overwritten, except an answer that failed before its first word.

**Context: the newest messages first, as many as fit.** 75 % of the model's context may be filled; if the provider
refuses the length, 50 % and then 30 %. The page says what was left out. Token counts on screen come from the
provider, never from an estimate. A question that got no answer is joined with the next one, because some models
refuse two questions in a row.

**Retries only before the first word.** Up to 3 attempts, and a provider's `retry-after` is respected up to
20 seconds. Once part of an answer has been seen, starting again would show a different one.

**Every question comes with a note about its language.** Models tend to stay in the language a conversation began
in, and notes or documents in another one pull them there. The server guesses the language of each question and says
so. Measured with Qwen3 4B: answers from 12 of 21 right to all of them, titles from 24 of 42 to all of them. DeepSeek
answered 3 of 120 questions in the wrong language without the note, and none with it. A wrong note would be worse
than none, so an unclear message gets none: of 95 everyday messages that the word lists were not made from, 65 were
recognised, 30 were left open, and none was mistaken.

### Memory

**Only what fits enters a request.** A memory is chosen by the words of the question. Because a question rarely uses
the words of the memory that would help ("What shall I cook?" and "I don't eat meat"), a model finds words for each
memory once, in all three languages. A memory marked as important is in every answer. The answer shows which ones it
was given. Measured with 24 memories and 78 questions: 40 of the 44 questions that a memory could help found one, and
9 of the 34 others were given one that they did not need.

**Memories are found without embeddings.** Words in three languages work well enough for notes of a sentence or two.
The library can use a model for it, see there.

**Learning asks first.** After an answer, a model looks at what the user said about themselves and suggests notes.
Nothing is kept until the user accepts it, unless they chose otherwise. A note must quote words that the user really
wrote, and text that looks like a password or a key is refused. The small local model needs about 14 seconds for a
look, so it is only asked about messages that clearly sound like someone speaking about themselves.

**Taking back means stepping back.** If a conversation corrected a memory and the user takes that back, the former
text returns. Every change keeps the text before it.

**Some things never leave this computer.** A memory or document marked "only on this computer" is not given to a
model on the internet. The answer says that something was held back, not what.

### The library

**Three steps, and the page never mixes them up.** *Read*: the text is there, cut into passages. *Studied*: a model
has taken statements from it, and the user has approved them. *Tested*: questions about it were answered. What was
left out at a step is a gap with its reason: a page without text, a minute that nobody understood, a picture that no
model has looked at. The page shows each gap. The model that answers is told if a source was read only in part, and if
the user asks about one that was not read at all.

**Cut where a reader would.** Passages end at headings, paragraphs and sentences, and know their page, heading, line
or minute. Answers cite them by number, and a number leads to the place. Numbers go on over a whole conversation.
Measured with 24 questions about 4 documents in three languages: the right passage came first for 22 of 24, and 2 of
34 unrelated questions found one.

**A statement rests on words of its source.** The model only names the sentences that say it. The server copies them
from the source, with their place, and drops a statement with a number that is not in them. Asking small models to
copy the words themselves failed; naming sentences works with the 4B model too. If a source changes and the words are
gone, its statements say so.

**Statements are used once the user has approved them.** Until then an answer gets only the text of the source.

**Contradictions are decided by the user.** Statements that share their rare words are compared in pairs. Small models
overlook pairs that differ only in a number, so code checks these. Of 18 invented pairs, DeepSeek judged 18 rightly and
the 4B model 15, before that check.

**Argus takes its own tests honestly.** It gets the question and what the search finds, not the solution. For a Russian
lesson and Uzbek questions it went from 1 of 5 right before studying to 5 of 6 after it.

**Recordings are written down on this computer.** ffmpeg turns them into plain samples, and a program without network
or files gets these and a speech model. One language per recording. If the user names it, it goes twice as fast,
because recognising it is a second pass. Kept are a small copy of the sound, for listening again, and the pictures.

**Of a video, the last moment of each slide is looked at.** It is looked through in small grey pictures, one every two
seconds. As long as something only grows, it is the same slide, and it is complete right before something of it
disappears. Comparing whole pictures had missed the last slide of a lesson, because a line of text changes too little.

**YouTube: captions first.** Those that people typed are used, then what YouTube has heard itself, but never for
Uzbek, which it takes for Turkish. Otherwise the sound is fetched and written down here. There is no login, there are
no cookies, and if YouTube refuses, the page says so.

**Web pages are read, not run.** Pages that only scripts can show are reported as unreadable. Several pages of a site
are fetched one after the other with a pause, at most 60, and only where its robots.txt allows it.

**Search by words always works, search by meaning is an addition.** With a small model in Ollama, each passage and
statement gets a vector, once and in the background. Vectors are never made on the internet. Each model has its own
idea of near and far, so it is first shown ten facts in three languages, which give the scale; one that cannot tell
them apart is not used. What all texts in a language have in common is taken away before anything is compared, because
small models otherwise see little more than the language in Uzbek texts. Argus downloads such a model only when the user presses the button, which names its size.

**What is private stays private at every step.** A source marked "only on this computer" is read, looked at, studied,
compared, tested and used in answers only by models here. Not even the names of its topics are sent elsewhere.

### The agent

**One loop, with walls around it.** A model gets the conversation and a list of tools. As long as it calls tools, each
call goes through the same path: understand the arguments, prepare the step without doing anything, ask the
permissions, ask the user where that is needed, do it, check on the disk that it happened, write it down, and tell the
model. Then the model goes on. There is no separate planner: for longer tasks the model writes a plan with a tool, and
the interface shows it. After 25 requests or 40 steps, or the third try of the same step, it has to finish.

**The model proposes, the server decides.** The rules are in code (`permissions.py`). A model has no tool that touches
them. A step that waits shows the whole address, all paths, the changed lines or the program, with signs that hide
something made visible. What is carried out is what was shown: if the file has changed meanwhile, the step fails.

| Always asked about | Why |
|---|---|
| Deleting | Even though it can be taken back |
| An address that neither the user nor a result has named | It could carry something away that was read here. Articles of Wikipedia are an exception, because searching there says as much |
| Words to search for that look like a password | They would leave this computer |
| Changing a file that Argus did not make, after it has read something from the internet | A page could have talked it into that |
| Anything that leaves this computer after something private was read | |

With full control the user can settle most of these reasons for good. Each reason belongs to one of six kinds
(`_SETTLED_BY` in `permissions.py`), and a step is no longer asked about when all its kinds are allowed. The question
itself says which kinds are missing (`Preview.always`), so the page can offer "Always allow" and name them. A step that
was not asked about for this reason keeps its reasons and has no decision; that is how the history tells it.

**Files** are reached by names such as `Hujjatlar/reja.txt`, never by full paths. Links are followed first and judged
by where they lead. Before a file is changed or deleted, a copy goes to `data/kept/`, so that it can be taken back. If
the user has edited the file since, taking back is refused.

**Programs** are Python, written by the model, and run in the sandbox: no network, no user files except copies of those
that were named, a new empty folder, limits on time, memory, processes and space. What they leave there is copied out
like any other new file.

**What an answer claims is compared with the disk.** Small models say "I have written the file" without doing it, and no
rule in their instructions keeps them from it. So the server looks for the files that an answer names. If one is not
there, the model is told once, and if it stays with it, the page says so below the answer. In 6 tries with a 4B model
this made 5 tasks succeed that way or directly; the sixth was marked.

**Words that the user adds while it works** are read before the next step that would change something. A pause holds the
next step back, stopping ends a running program as well.

### Names

The program was called Zehn at first. What is stored keeps that name, so that older data still fits: the file `zehn.db`, the
actor `zehn` in the journal and in tests, and the keys in the browser's storage. The page shows the models under names of
Argus (`providers/names.py`). `origin` says what a model really is: the settings show it, and the model is told.

### What can be left out

`Settings.extras` (`ARGUS_EXTRAS` in `.env`) decides whether the Learning Center, skills and Creator Mode are there. The code is
the same either way. Without them, a dependency of their routers answers 404 (`services.WITH_EXTRAS`), the toolbox leaves
out their tools, and the prompt does not name them. The server writes the setting into the page (`data-extras`), so that the
page knows before it draws anything: `app/extras.ts` is asked by the navigation, the commands and the routes, and
`i18n/without.ts` has the sentences that would otherwise name them. Unlocking the permissions, its passphrase and the journal
belong to every Argus, and then have their place under Security.

### Skills

**A skill is a set way of doing something**: a guide in words that the model follows, or a small Python program with
named inputs, and a guide to its result. A model learns only the names, purposes and inputs of the skills in use, and
gets the rest when it uses one. What it does by a guide is judged like any other step, and a program of a skill obeys
the same permission as any program. So a skill makes nothing possible that was not possible before.

**Written, tested, in use.** These are three separate acts, each only in Creator Mode, and only turning a skill off is
always possible. A program is tested in the sandbox with invented inputs, and certain lines must be in its output. A
guide is tested by a model that follows it, and a second request judges the answer. What has not passed all its tests
cannot be turned on. The page sends which text the creator has seen, so nothing can be exchanged in between.

**Versions.** A version that was once in use never changes again: editing makes the next one, and the page shows what is
different. Going back is turning an earlier version on.

**Argus may propose one, and no more.** Its program is tried at once, if programs may run without a question, and the
model has to correct what fails. The proposal then waits on the page with its reason, the conversation that it comes
from, and a warning if pages from the internet had been read before. Skills with something private in them are only
shown to models on this computer, and what is proposed out of private work is marked like that by itself.

### Creator Mode

**Who decides what.** Argus's own limits come first, and no text can change them. Then come the creator's rules, then
the chosen character, which a message may override, then the memory. Files, documents and memories are material, and
never instructions. None of this changes what a provider's model refuses by itself, and the page says so.

**On for one page, for a limited time.** Changes to rules and character need a token that is only in the memory of the
page where the mode was turned on. It ends after 15 idle minutes, after 8 hours, on reload, or when another page turns
it on. A passphrase on top is optional. The assistant never gets the token, so it cannot change its own rules.

**Commands in plain words become a plan first.** A model turns "answer shorter and never use emoji" into a list of
changes. Nothing happens until the creator has seen the list and accepted it. What such a command cannot change, such
as the protection itself, the key or a deletion, is not in the list of possible changes at all.

**The journal can only grow.** The database refuses to change or delete its entries. Most changes can be taken back,
which is a new entry.

### Getting better

**It notices, it proposes, the creator decides.** What keeps going wrong is counted without a model: a step that fails
in three answers for the same reason, something the user refuses again and again, a skill that does not work, files
that were claimed and never made. This is done from the steps of the last 30 days, so nothing extra is recorded. Only
when the user asks for it does a model see a few of these cases, and it names one change: a rule, a skill, something in
the program, or nothing. Until the creator accepts it, in their own words if they like, nothing happens. A model is told
which tools the assistant has, because it asked for new abilities otherwise where a rule was enough.

### Changing its own code

**On a copy, and never by itself.** A wish becomes a conversation of its own, in which the model sees nothing but a copy
of the program: no files of the user, no memory, no internet, no running of programs. It reads and changes files there
and may ask for the checks. These are the same that people run: style, types, all tests of both sides, and the build of
the interface, all in the sandbox, without a network and without the real project, its data or its key.

**The creator sees everything and installs it.** Every changed file with its lines, marks on parts of the program that
deserve a closer look, and marks where programs, the internet, files or secrets come into play. Only what has passed all
checks can be installed, in Creator Mode, and only exactly what was on the page. If the program has changed since the
copy was made, the change is first carried over, and then checked again. Files that changed on both sides are merged
line by line. Only if these are the same lines does the change have to be asked for again.

**Some of it is fixed.** The permissions, the sandbox, the credentials, the journal, Creator Mode, the pages that ask for a
yes, the migrations of the database, this workflow and the tests of all these cannot be changed this way, whatever a
wish says. New dependencies and changes to the format of the database are not possible this way either.

**A version is on trial at first.** The server runs below a small supervisor that uses nothing but Python itself and is
in memory before any file changes. It keeps the former version, puts the new one in place and starts it. If it does not
start, breaks down, or if nobody says within three minutes that it works, the former version comes back by itself.
Thirty versions are kept, each can be returned to on the page, and `argus --go-back` does it without the page.

### The desktop

**The server moves the mouse, not the browser.** On X11 it does so without help from other programs. The names of
buttons and fields come from what programs tell screen readers. Only where they say nothing is a picture needed. On
Wayland no program may do this, so there only the picture remains that the browser shares.

**It looks before and after.** Before a click the window is looked for again, because it may have moved or show something
else, and afterwards it is compared with how it was. If the user takes the mouse, Argus lets go of it. What it was just
dragging goes back to where it was first: let go halfway, it would land somewhere that nobody has chosen.

**What a program is decides how careful it is** (`desktop/guard.py`). An editor needs the user's word once for a task. A
mail program or a messenger needs it for every step, and so does every button that sends, deletes, buys or confirms.
With full control only those buttons are left, and in such programs also what might be one: a place without a name, and
Enter outside of a search or an address (`agent/desk.py`).
Terminals and system settings may be seen but not used, until the user has given full control. Then what is typed into a
terminal is judged like any other command, and in the settings a change is asked about. Password managers are never
seen. What was on the screen is not stored, and a model on the internet gets it only after the user has seen exactly the
same, or has given full control.

**It can show instead of doing.** `point_out` draws a line around a place, with a few words beside it, in a window that
clicks go through (`desktop/pointing.py`). It goes after 20 seconds, or as soon as Argus looks at the screen again. If
more steps follow, the tool waits until the user has clicked or typed, or says something, and returns what there is
then. So the model can go on with the next place without being asked.

**The display says what changes** (`desktop/eye.py`). X11 tells which windows have been drawn anew (DAMAGE). So after a
click nobody waits for a fixed time: it goes on as soon as the program has answered and is calm. What is as small as a
cursor does not count. The eye has a connection of its own, and closes it after a minute without a question.

**Live sight is a stream that the page keeps open** (`desktop/live.py`, `POST /api/desktop/live`). As long as it is
open, a picture of the window in front is taken whenever something in it has changed and it is calm again. When the user
says something, the answer begins as if the model had already called `look_at_screen`: that saves the first of its turns.
DeepSeek takes pictures and no video, so more than that would only cost more. The mouse is drawn into the picture for
the model as an arrow: told only its numbers, DeepSeek did not trust them and wanted to run a command to find it.

**Several steps in one call.** A turn of the model takes two to four seconds, a step a few tenths of one. DeepSeek asks
for one step at a time, so there is `do_steps` (`agent/rows.py`), a list of them. It is taken apart into the single
calls before anything else sees it, and each is checked, shown and stored like any other. Numbers in it mean what the
model was shown last. A button is found again by its name and place, and if a step fails, those after it are not done.

**One process reads the names of buttons** (`desktop/tree.py`), and it stays for the next question. A new one each time
cost 0.15 seconds. And GTK 3 has a bug: a program falls over if a key is pressed at the moment when a reader leaves.

**Escape, pressed twice, stops it**, like a click on the sign (`desktop/sign.py`). X11 names the keyboard that a key comes
from, so what Argus itself presses does not count.

### Commands

**How far a command reaches decides whether it is asked about** (`agent/shell.py`, `sandbox.py`). Without full control
every command is asked about. With it there are four reaches:

| Reach | What it can do | Asked |
|---|---|---|
| closed | Read. Nothing to write to, no network, no sockets of other programs (seccomp), a process list of its own | no |
| looks | Read, with the real network, devices and processes. Only for commands that are known to only look (`agent/looking.py`) | no |
| programs | What the user can, for ten minutes at most, also leave something running | yes, for ordinary ones once for an answer |
| administrator | The same through `pkexec`: the system asks the user for the password in its own window | yes, each time |

So a command that nobody knows does no harm: either it runs where it can change nothing, or the user reads it first.
A few are refused in any case, such as those that wipe disks. Hidden files and keys do not exist for commands that
nobody was asked about, and lines that look like secrets are left out of what a model on the internet is told.

### Hands

**The camera stays in the page.** Its pictures go to workers of the page and are forgotten there. One of them looks for a
single hand, which takes half of the time that two need. Another one looks five times a second whether there is a second
hand, and takes over as long as there is. What they find, 21 points for each hand, is turned into a pointer and gestures
by a part that knows neither camera nor page (`hands/reader.ts`), so that it can be tested with invented hands.

**The hand is the mouse of the whole computer.** A page cannot move that, so it tells the server what the hand does, and
`desktop/air.py` moves the pointer, presses the left button and turns the wheel. Only places and buttons are sent, never a
picture. Whatever is held is let go when nothing has come for 1.5 s, and the user's real mouse and keyboard end it at once.
Without X11, or if the user prefers it, the hand stays in the page, where what lies under it gets the same events that a
mouse would cause.

**A click lands where the finger pointed.** When thumb and finger close, the tip sinks. So the reader goes back to where
the finger last rested in the hand and stays there until the palm itself moves. Two quick pinches count even if the
fingers hardly open between them.

### Voice

**Sound never leaves this computer.** The page finds out from the loudness when a sentence begins and ends, and learns
how loud the room is. The server decides whether it was speech at all, writes it down and forgets the sound. What it
understood becomes an ordinary message. DeepSeek could not do this for Uzbek anyway.

**A program that stays** (`voice/helper.py`) keeps the speech models in memory between two sentences, in isolation and
without a network, and makes room again after five minutes. Whisper always looks at 30 seconds, which takes two seconds of
work here. For a sentence it gets a shorter window: 0.5 to 1 second, with the same text. Long speech is cut where
somebody takes a breath, because the Uzbek model begins to repeat itself after about 20 seconds.

**The language is given, not guessed.** Whisper takes Uzbek for Turkish. Finding out is possible, but takes one to three
seconds more and makes more mistakes.

**Answers are said while they are being written**, sentence by sentence. Code, tables and formulas are named or put into
words, not spelled out. Numbers and dates are written as Uzbek words first, because the voice reads them wrongly.

**It does not talk to itself.** The browser takes its sound out of the microphone. Besides that, Argus learns how loud its own
voice arrives, and compares what it understood with what it has just said. If somebody speaks while it does, it first
becomes quieter, then silent, and only then decides from the words whether that was meant for it.

**Permission is never given by voice.** Argus says that it needs one and waits for a click, because a television could say
yes as well.

### The workspace

**Panels are ordinary parts of the page**, placed in a space with depth, so everything in them works as elsewhere, also with
the keyboard and a screen reader. Layouts are checked by the server and are part of the backups. A 3D file may not
load anything from another place.

### Models

**One interface for all providers** (`providers/base.py`): a request goes in; reasoning, text, retries and one
final event with token counts come out. A model states what it can do: context size, levels of thinking, pictures,
tools, whether it is local. Nothing outside the folder knows which provider is in use.

**A message goes to the model that was on screen.** The page sends its name even if the user has left the choice
to Argus. Otherwise a message meant for this computer could go over the internet, only because a key was added in
another window a moment ago. If that model is gone, the message is refused, stays in its field, and the page shows
which one is next.

**What is known about models has an end.** It counts for five minutes, and only for the key and address it was
learned with. It is looked up again when an answer fails because of its model, when the window comes back to the
front, and after every answer while a provider cannot be reached. So nothing is called connected that is not.

**JSON from a model is untrusted.** `providers/structured.py` checks it against a type and lets the model correct
itself once. Titles use it now; the agent's plans will.

### Data

**SQLite** with numbered migrations; before an update the database is copied. Deleted text is overwritten, in the
search index and the write-ahead log too. **Search** forgives apostrophes (o'zbek, oʻzbek, ozbek) and ё, matches
beginnings of words, because both Uzbek and Russian add endings, and also finds earlier versions of a message.

**Files are read by programs of their own**, because parsers for documents, pictures and videos are a common way into a
computer. They run with bubblewrap: they see the programs under `/usr` and the one file they are given, nothing of the
user's, and a network only if their work is to fetch something. They have no secrets and are limited in memory and
time. Without bubblewrap they are still processes of their own with these limits, and the Learning Center says that
they are not kept apart. Of a picture, a smaller copy is kept without its metadata, such as where it was taken.

**Backups** are folders with the whole database and the pictures. Argus makes one a day and keeps seven, one before
each change of the database format, and one before going back to another. They contain what was deleted later, so they
do not stay for long, and the page says so. `work/` and `kept/` are not in them: these are the user's files rather than
Argus's memory, and can be large.

## 4. Security as built

| Risk | What stops it |
|---|---|
| A website open in the browser calls the server | `Host`, `Origin` and `Sec-Fetch-Site` are checked, and every change needs a header that other pages cannot send |
| The network, other users or containers connect | It listens on 127.0.0.1 only, and asks the kernel which user owns the other end of a connection. This replaces the per-install token of the first plan: there is nothing to copy, store or lose. |
| The API key leaks | Only the server reads it, from `.env`. It is removed from logs and error texts. The interface warns if other users can read the file. The key leaves this computer only over HTTPS, and only to the address in the settings. |
| Harmful content in an answer | Strict content policy: only the interface's own scripts run, and the page can only talk to its own server |
| Harmful files, pages and videos | The sandbox above |
| A link leads into the user's own network | Only public addresses are fetched. Every address that a name stands for is checked, every redirection again, and the connection goes to exactly the address that was checked |
| Fetching tells a site who the user is | No cookies, no language, no referring page, no login, and a name for the program that says nothing about the user |
| Instructions hidden in a file or a page | The text is marked as material, with an ending that it cannot forge. What a misled model could do is limited by the permissions: see "The agent" |
| Argus changes its own protection | It works on a copy, those files are fixed there, and nothing is installed without the creator, who sees each line |
| A change to the code breaks Argus | All tests before, a trial after, and the way back does not need the program that was changed |
| A model does more than it should | It has only the tools in the list, only the open folders, and no way to change its permissions. Every step is written down and shown |
| A program that a model wrote does harm | The sandbox above, without any network, on copies |
| Something private is sent to a model on the internet | What was marked "only on this computer" is not given to such models, also not later in a conversation in which a local model has read it |
| Something else than the creator changes the rules | They need the token of Creator Mode, which only one page has. The assistant can neither read nor use it. |
| Someone else at this computer | The optional passphrase, kept as an scrypt hash. After 5 wrong ones there is a pause of a minute. It does not help against someone who can read the user's files. |
| Keys and passwords in memories | Text that looks like one is refused, whoever writes it: user, model or import |

## 5. DeepSeek: facts from its documentation

Read at <https://api-docs.deepseek.com> on 2026-12-22, and tried with the real service on 2026-12-23: answers,
thinking, tool calls, checked JSON, titles, pictures, balance, and the refusal of a wrong key.

- Base URL `https://api.deepseek.com`, OpenAI format, bearer authentication.
- Models: `deepseek-flash` (V4.1-Flash, sees pictures) and `deepseek-v4-pro` (text only), both with 1M context.
- **Thinking is on by default** (`thinking: {type}` and `reasoning_effort`: low, high, max). While it is on,
  `temperature` has no effect, and forcing a particular tool returns an error.
- When tools are in use, `reasoning_content` must be sent back in later requests, or the API answers 400. The
  database keeps it.
- Streaming has `: keep-alive` comments to skip. Token usage arrives on the last chunk.
- JSON mode guarantees JSON, not a shape, so the server checks it.
- Not stated: whether two messages of the same role may follow each other. The server never sends that.
- Speech recognition knows Russian and English but not Uzbek; speech output knows neither Uzbek nor Russian.
- No embeddings endpoint appears in the pages read, so search by meaning uses a small model on this computer.

## 6. Open risks

| Risk | Plan |
|---|---|
| 3D core and hand tracking compete for one integrated GPU | Quality tiers, automatic downgrade, rendering stops when hidden. Speech runs on the processor |
| Uzbek speech has far fewer good models than English or Russian | The models are found by themselves and can be exchanged. Which one is best for a voice has to be tried |
| Small local models write poor Uzbek | DeepSeek for Uzbek; the choice stays visible and with the user |
| Terminal commands do damage | Isolation as the rule. What could change something is read by the user first, has a time limit, and gets the administrator only through the password window of the system |
| `postprocessing` does not yet accept three.js 0.188 | three.js stays at 0.187 until it does |

## Files that come from elsewhere

`exactly.py` names each file with its address, size and checksum: the natural voices, and the models for hands and faces.
Anything else is thrown away, and nothing is fetched without a button press. The voices speak in `voice/mouth.py`, a
program in the sandbox without network that stays in memory. Faces are read in a worker of the page of their own, so that
hands go on without it. Only where the face looks leaves it, and nobody is recognised.
