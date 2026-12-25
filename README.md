# Argus

A personal AI assistant that runs on your own Linux computer, does real work there, and asks before anything that matters.
Argus is the watchman with a hundred eyes in Greek myth, who never slept altogether. The interface speaks English, Uzbek and Russian.

![The start page of Argus](.github/images/home.jpg)

- **Talk and work:** with a model on your own computer (through Ollama) or with DeepSeek. It plans tasks, reads and writes
  files in the folders you open for it, looks things up, and writes and runs small programs.
- **Use the computer, if you allow it:** look at the screen, open programs, use mouse and keyboard, run commands.
- **Speak and point:** conversations by voice, and your hand in front of the camera as the mouse. Both are understood on
  your own computer.
- **More, if you turn it on:** learning from books, pages and videos, skills that you have tested, and changes to its own
  code that you have looked through. These are [off at first](#what-is-off-unless-you-turn-it-on).

## Security is the point

An assistant that reads web pages and can also run commands is a target: a page can hide instructions for it. So the model
only proposes, and the server decides.

- **Permissions** in code, not in the prompt. Each step is judged by what it reaches, and what matters is asked about.
- **What was read is not trusted.** After Argus has read something from the internet, changing your files is asked about,
  unless you have allowed it for good.
- **A sandbox** (bubblewrap) for programs that a model wrote and for files from elsewhere: no network, none of your files.
- **Commands** are sorted by how far they reach. What only looks runs read-only.
- **A journal** that can only be added to, taking back, and a stop button.

![How much Argus may do alone](.github/images/security.jpg)

What it protects, from whom, and **what is left over** is in [docs/SECURITY.md](docs/SECURITY.md).

> **Before you try it:** this is a young project by one person, and nobody else has examined it yet. Everything powerful is
> off at first. "Full control" and "Always allowed" give a language model your own rights, and models make mistakes. Try
> them on a computer or an account where nothing can be lost. Never make the server reachable from a network.

It was built and tried on Linux with KDE and X11. What works, how it was tried, and what nobody has tried yet is in the
[roadmap](docs/ROADMAP.md). How it is built is in the [architecture](docs/ARCHITECTURE.md).

## Start

Needs [uv](https://docs.astral.sh/uv/) and Node 22.12 or newer. Run everything in this folder.

Once, and again after the code has changed:

```bash
npm --prefix web install && npm --prefix web run build
```

Every time:

```bash
uv run --project server argus
```

Then open <http://127.0.0.1:8765> in Firefox or a browser like Chrome. Ctrl+C in the terminal stops it. Only you
can reach it: not the network, not other websites, and not other users of this computer.

If you want it in the menu of applications, run this once. It then starts in a window of the terminal and opens the
page. Closing that window ends it. `--menu off` takes it out again.

```bash
uv run --project server argus --menu on
```

## Connect a model

Argus is the program, not a language model of its own. The page has names of its own for the models behind it: **Argus
Flash** and **Argus Pro** are DeepSeek's Flash and Pro, and **Argus Local** are the models of your Ollama. **Settings** show
which is which.

**DeepSeek.** Create a key at <https://platform.deepseek.com/api_keys>, top up the balance there, and run:

```bash
uv run --project server argus --key
```

It asks for the key without showing it, checks it and saves it in `.env`, which only you can read. A running
server uses it at once. The key never reaches the browser, the database or the log.

**Models on this computer.** If [Ollama](https://ollama.com) is running, its models appear by themselves. When
one of them answers, nothing leaves this computer.

If you have not chosen a model, DeepSeek answers when it is connected, otherwise a local model that fits into
memory. A cloud beside a model's name means that the conversation is sent over the internet.

## Make it yours

- **Memory:** Argus suggests what to remember, and you decide. Each memory can be marked so that no model on the
  internet ever gets it.
- **Permissions:** to give Argus more, unlock them first, under **Security**. They lock themselves after 15 minutes without a
  change. Taking something away needs no unlocking. The journal below shows what was changed, and most of it can be taken back.

You can protect the unlocking with a passphrase. If you forget it, this removes it:

```bash
uv run --project server argus --forget-passphrase
```

## Let it do something

Just ask for it. Argus takes the steps that are needed, and you see each one. While it works you can add something, let
it rest, or stop it.

- **Folders:** at first Argus has only a folder of its own, `data/work/`. Under **Security** you open others, for
  reading or for changing, also only for models on this computer. Hidden files, keys, and Argus's own files stay closed.
- **How much it does alone:** it advises, asks each time, leaves out risks without asking, asks before what matters (the
  usual choice), asks only about risks, or is always allowed. Deleting, opening an address that nobody gave it, and
  changing your files after it has read something on the internet are what matters. Loosening any of this has to be
  unlocked first, tightening never does.
- **Full control:** one button under **Security** and under **Computer** opens your home folder, the screen, programs,
  terminals, the settings of the system, and commands with the real network. Argus then does the work itself: it looks
  at your network, your system and your files without asking. It asks before it deletes, sends, buys or confirms
  something, before commands that change the computer, and before it installs anything. If a command needs the
  administrator, you type the password yourself into the window of the system. Another button takes all of it back.
  Password managers, files of wallets and keys, and Argus's own files stay closed. What it reads and sees goes to the model
  that answers.
- **Always allowed:** with full control you can say once and for all that Argus need not ask about commands that change
  something, changing and deleting files, deleting for good, sending something to the internet, buttons that send, buy,
  delete or confirm, and changing the system: each of them alone with a switch under **Security**, or all of them with the
  level "Always allowed". The same is on the question itself: **Always allow** says what that covers, and then does this
  step too. What was done that way says so in the conversation. It still asks before a password, a key or something
  private goes to a model on the internet, and before it tests how well a network or a computer is protected.
- **Taking back:** what it wrote, changed, moved or deleted can be taken back below its answer, for 60 days.
- **Programs:** what it writes runs without a network, away from your files, and only for a short time. This needs
  [bubblewrap](https://github.com/containers/bubblewrap).
- **Looking things up:** in Wikipedia, and on pages you or its results name. For the whole web, give it a
  [SearXNG](https://docs.searxng.org) of your own: `ARGUS_SEARCH_URL=http://…` in `.env`.

**Tasks** shows everything it has done, step by step, and **Command Center** what it is doing now. A small local model
has fewer tools and makes more mistakes. The steps say what was really done, whatever the answer claims.

### Let it use this computer

Three switches under **Security**, all off at first: looking at the screen, mouse and keyboard, and commands with your
rights. **Computer** shows what Argus sees, which programs it can open, and what is missing on this system.

- A model on the internet gets the text and the picture of your screen only after you have seen exactly them, unless you
  have given full control.
- While Argus uses the mouse, a small sign on the screen says so. Move the mouse yourself, and it lets go. Press the sign,
  or Escape twice, and it stops.
- **Live sight:** press the eye beside the field for writing, and Argus watches your screen until you end it. Then “What
  is this?” is enough: it knows which window is in front of you, what has just changed, and where your mouse is. What it
  sees goes to the model only when you say something, and nothing of it is written to the disk.
- Ask “where is …?” or “show me how”, and it draws a line around the place on your screen, with a few words beside it. If
  it takes you several steps, it notices when you have done one and shows the next.
- How fast it moves the mouse is up to you, under **Computer**.
- Password programs, password fields and the lock screen are hidden from it, and so is its own window. Terminals and the
  settings of the system it only uses with full control.
- Each command that could change something is shown to you in full. Those of the administrator are refused, unless you
  have given full control. Then the system asks you for the password.

This works on X11. On Wayland, only the picture that the browser shares is available.

## Talk with it

Under **Voice studio** there are natural voices to download, one for each language. They run on this computer. The Uzbek
one may not be used commercially. Without them, Argus speaks with simple voices.

The round button at an empty message field begins a conversation by voice. Speak, stop for a moment, and Argus answers
aloud. Speak while it does, and it stops to listen. "Stop" makes it silent, "goodbye" ends the conversation. The microphone
beside it only writes what you say into the field. Under every answer there is a button that reads it aloud.

**Voice** has the language you speak, how long a pause may be, the voices, and a place to try your microphone. It is on only
while its sign stands in the upper corner. What you say is written down on this computer, by a speech model
for faster-whisper that is already in `~/.cache/huggingface/hub`, and the sound is forgotten. Voices need `espeak-ng`:

```bash
sudo apt install espeak-ng
```

These voices are simple and sound like a machine. With loudspeakers, Argus may hear itself; headphones help.

## Work with your hands

**Hands** turns the camera on, and off with one key. The pictures are looked at in the browser and go nowhere, not even
to Argus's server. The hand is the mouse of the whole computer, also while you look at another program:

- The pointer follows your index finger.
- **Thumb and index finger** together are the left button. Touch to click, twice to open something, hold to drag.
- **Thumb and middle finger** together take hold of what is under the pointer. Move the hand, and the page goes along.
- A ring around the pointer shows what the fingers do. The tab at the upper edge of the screen turns the hand off, and the
  mouse on your table and the keyboard always go first.

Press "Adapt to my hand" once: point at two dots, then pinch both ways. An open palm, a fist, a raised hand, a swipe, and
two hands each do something that you can choose. The model for this comes from Google (7.8 MB), and is fetched only when you
press the button on that page.

**Workspace** holds up to twelve panels around the core: the conversation, what runs now, notes, and 3D objects, either ready-made solids with their formulas or your own STL, OBJ and GLB files. Move them with
the mouse, the keyboard or your hand, and save arrangements under a name. It is a picture with depth on an ordinary
screen, not a hologram.

## What is off unless you turn it on

Three parts are in this repository but not in a fresh Argus: the **Learning Center**, **skills**, and **Creator Mode**, with
the rules, the character and the changes to Argus's own code. They reach furthest and need the most care. Without them, their
pages are not there, the server refuses their addresses, and the model does not get their tools.

To have them, write this line into `.env` in this folder and start Argus again:

```bash
ARGUS_EXTRAS=on
```

Taking the line out hides them again. It deletes nothing that you made with them.

- **Creator:** turn on Creator Mode to change the rules and the character, in plain words or by hand. Everything that is
  changed is in the journal, and most of it can be taken back. It is also what unlocks the permissions then, and has the
  same passphrase.

### Teach it

In the Learning Center, drop files, paste a link, or explain something in your own words. For each, Argus asks whether
models on the internet may read it, or only those on this computer.

| | Needs |
|---|---|
| PDF, EPUB, Word, slides, text, Markdown, code, ZIP archives | nothing more |
| Web pages, and the pages below one; public projects on GitHub | an internet connection |
| Pictures, diagrams, slides in videos | a model that sees pictures, such as DeepSeek-V4.1-Flash |
| Scanned pages | the same, and `pdftoppm` from Poppler |
| Recordings and videos | `ffmpeg`, and a speech model for faster-whisper on this computer |
| YouTube videos | the same, and Deno or Node. If a video has usable captions, no speech model |

Files and pages from elsewhere are read by programs that are kept apart from everything else on this computer, if
[bubblewrap](https://github.com/containers/bubblewrap) is installed. Without it the page says so.

The page says what this computer has, what is missing, and which speech model writes down which language. Argus uses the
speech models that other programs keep in `~/.cache/huggingface/hub`, and never changes them.

A source goes through three steps, and the page shows how far it is: **read**, **studied** (Argus suggests statements,
and you approve them), and **tested** (you or Argus answer questions about it). What could not be read is listed with
the reason. Answers use the text of a source at once, and statements only after you approved them.

**Search by meaning** finds a passage even if the question uses other words or another language. It needs a small
model that runs in Ollama. The page offers to download it, and does so only when you press the button. The model knows
Russian and English well and Uzbek only a little, so an Uzbek question in other words is still missed now and then.

### Skills

What you want to be done in the same way each time can become a skill. In **Skills**, write a guide or a small program,
or begin with an example. You can also ask in a conversation: “make a skill for me that …”. Argus then writes and tries
it, and you decide. A skill is used only after it has passed its tests and you have turned it on, and you can always go
back to an earlier version.

### Let it get better

Under **Creator**, Argus shows what keeps going wrong: a step that fails again and again, something you have refused
several times, a skill that does not work. Ask it for a proposal, and it names one change: a rule, a skill, or something
in its own program. You can put it in other words, accept it, or leave everything as it is.

**Argus's own code** is on the same page. Say what should be different, and Argus changes a copy of its program, writes
tests for it and runs all others. You see each changed line. Only what has passed everything can be installed, and only
by you. Afterwards the new version is on trial for three minutes: if you do not say that it works, or if it does not
even start, the former one comes back by itself. You can go back to any earlier version on the page, or without it:

```bash
uv run --project server argus --go-back
```

What protects you and your data cannot be changed this way: permissions, the sandbox, the journal, Creator Mode and this
way of changing things. It needs a model with a large context, such as DeepSeek, and the tools for developers: `uv sync`
in `server`, `npm install` in `web`, and [bubblewrap](https://github.com/containers/bubblewrap).

## Your data

Everything is in `data/`: conversations, memories and what was learned in `zehn.db`, attached pictures in `files/`,
the files, pictures and sounds of sources in `library/`, and `backups/`. Of a video or a recording Argus keeps a small
copy of the sound and the pictures it looked at, not the file itself. What it makes without another place for it is in
`work/`, and how files were before it touched them is in `kept/`. These two are not part of the backups.

Argus makes a backup every day and keeps the last seven, and one before it changes its format. You can make more, go
back to one, or save everything as a file under Settings. What you delete is overwritten in the database and in the
search index, not only hidden, but it stays in older backups until those are gone.

## Develop

The interface with hot reload is at <http://localhost:5273>. It needs the server as well, so use two terminals:

```bash
uv run --project server argus
```

```bash
npm --prefix web run dev
```

| In `web/` | |
|---|---|
| `npm test` | Unit and interface tests |
| `npm run lint` | Code checks |
| `npm run build` | Type check and production build |
| `npm run api` | Generates the API types again after the server's API has changed |

| In `server/` | |
|---|---|
| `uv run pytest` | Tests, without a network or a model |
| `uv run pytest -m live` | Tests with the real models that are connected. DeepSeek charges for its part. |
| `uv run ruff check . && uv run ruff format --check . && uv run mypy src tests` | Code checks |

### Find your way around

- `web/src/app/destinations.ts` and `routes.tsx`: the sections and their pages.
- `web/src/state/assistant.ts`: what the assistant is doing. The 3D core follows it.
- `web/src/core3d/behaviours.ts`: how the core looks in each state. Start here to change its character.
- `web/src/design/tokens.css`: colours, type and spacing.
- `web/src/i18n/`: all texts in English, Uzbek and Russian.
- `server/src/argus/chat/runs.py`: how an answer is written, from the request to the saved text.
- `server/src/argus/chat/prompt.py`: what the model is told before a conversation.
- `server/src/argus/agent/acting.py`: how a step is checked, asked about, carried out and written down.
- `server/src/argus/agent/permissions.py`: what needs the user's word.
- `server/src/argus/memory/recall.py`: which memories an answer is given.
- `server/src/argus/knowledge/service.py`: what happens to a source, one step after the other.
- `server/src/argus/knowledge/finding.py`: which passages and statements an answer is given.
- `server/src/argus/sandbox.py`: how programs that touch other people's files are kept apart.
- `server/src/argus/desktop/`: how the screen is read, and mouse and keyboard are moved.
- `web/src/voice/`: when a sentence is over, what is said aloud, and how to interrupt.
- `server/src/argus/voice/`: how sentences are written down and turned into sound.
- `web/src/hands/`: how a hand in front of the camera becomes a pointer.
- `web/src/features/spatial/`: the workspace.
- `server/src/argus/creator/`: rules, character, and commands in plain words.
- `server/src/argus/providers/`: one file per AI provider. Adding another means adding a file here.

## How it was made

The idea, the requirements, the security decisions and the trials on a real computer are by the owner of this repository.
The code, the tests and these documents were written with an AI tool, Claude Code by Anthropic, under their direction.

## License

[MIT](LICENSE). Libraries, models and voices are not part of this repository and keep their own licenses. Libraries come from
npm and PyPI. Models and voices are fetched only when you press a button; the Uzbek voice (Meta MMS, CC BY-NC 4.0) may not
be used commercially.
