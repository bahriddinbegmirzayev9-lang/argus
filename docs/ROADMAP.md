# Roadmap

A phase is done when its code runs, its tests pass, and it has been exercised in a real browser
(and against the real service, where one is involved). The app stays runnable after every phase.

| Phase | Status | Scope | Done when |
|---|---|---|---|
| 1 | Done | Design system, app shell, 14 sections, settings, command palette, en/uz/ru | Every control on screen does something; settings survive a reload |
| 2 | Built, real microphone check open | State machine, 3D core, quality tiers, microphone level | All ten states look different; listening follows the real microphone |
| 3 | Done | Conversations: streaming, Markdown, code, formulas, attachments, versions, history, groups, search | A conversation can be held, found again and continued, also after failures |
| 4 | Done | Server, provider interface, DeepSeek and Ollama, key storage, usage | A real streamed reply from DeepSeek; key never reaches the browser |
| 5 | Done | Memory, rules, knowledge, retrieval, export and import, backup, Creator Mode for all of these | Memories survive restart; only relevant ones enter a request |
| L | Done | Learning Center: books, pages, code, pictures, recordings, videos and YouTube are read, studied and tested; contradictions; search by words and by meaning | A question about a lesson is answered with the page or the minute, and what could not be read is named |
| 6a | Done | Agent loop, tools, permission engine, approvals, record of steps, taking back, stop button | A multi-step task runs, asks before risky steps, and can be stopped |
| 6b | Done | Skills with tests and versions, proposals, and changes to Argus's own code, all in Creator Mode | A proposed skill is tested, approved, used, and taken back; a wish about the program is carried out, tested, installed and taken back |
| 7 | Built, real voice and microphone open | Speech recognition, speech output, turn-taking, interruption, dictation, its name as a signal | A spoken exchange in each of uz, en, ru, with measured latency |
| 8 | Built, real hand and camera open | Hand tracking, air mouse, gestures, calibration | Clicking and dragging by hand works with a laptop's camera, in every program |
| 9 | Done on an invisible desktop, real session only looked at | Desktop bridge for X11, screen, programs, mouse and keyboard, commands | Each action is verified after it runs, and is reversible or approved |
| 10 | Done | Floating panels, 3D objects, saved layouts, mouse, keyboard and hands | Layouts restore exactly |
| 11 | Done | Threat model, a test over every address, load, frame rates, accessibility, entry for the menu | Security checklist passes; Tauri decision made on measurements |

The basic permission engine is in phase 6, not phase 11, because no tool should exist before the
thing that restrains it. Phase 11 reviews and hardens it.

The Learning Center (L) was added along the way and built before phase 6. It replaces the section "Knowledge" of phase 5.

The Learning Center, skills and Creator Mode are off in a fresh Argus. `ARGUS_EXTRAS=on` in `.env` turns them on.

Creator Mode is not a phase of its own. It is the place where the owner decides about each part, so it grows with
them: rules, character, memory and journal came with phase 5, the rest comes with the agent in phase 6.

## State after phase 7 (2026-12-24)

- Conversations by voice from everywhere, dictation into the message field, reading single answers aloud, interrupting,
  "stop" and "goodbye", answering only to its name, a choice of voice, speed and loudness, and a page to try the
  microphone.
- **Everything stays on this computer.** The speech models are the ones that were there already, nothing was downloaded.
- **Measured** with sentences spoken by a computer voice, through an invented microphone in Chrome: a sentence of 3 to 6
  seconds is written down in 0.5 to 1 second, 24 seconds of speech in 2.7 (Russian: 4.9). A sentence is taken as finished
  after about a second of silence. The first spoken word came 4.5 (Uzbek, Russian) to 6.5 seconds (English, with a long
  first sentence) after the end of the question. Two of these are the pause and the writing down, the rest is the small
  model on this computer. "Stop" and "goodbye" were understood in English while it spoke.
- An answer in which a small model says the same thing again and again is stopped, and says so. This happened to the
  local model in Uzbek, and all other answers had to wait for it.
- **Not verified:** a person's voice at a real microphone, echo from real loudspeakers, and how well natural Uzbek and Russian
  are understood. The computer voice was understood well in English, with mistakes in Uzbek and Russian. No model
  writes the name "Argus" reliably, so answering only to the name needs trying.
- **Natural voices** were added on 2026-12-24: Piper "irina" and "lessac" (63 MB each, MIT), and Meta's MMS for Uzbek in
  Cyrillic letters (114 MB, CC BY-NC 4.0). Argus's own recogniser wrote down every Russian and English test sentence
  nearly word for word, the Uzbek ones with mistakes. A sentence is ready after 0.1 to 1.3 s. No person has judged them.
- **Face and gaze** were added on the same day: the core follows the head, and answers can be limited to what is said
  while looking at the screen. Tried only with invented faces: the file (3.6 MB) comes when the user presses the button.
  Not built: covering the page when nobody, or somebody else, is there.
- **Hands became faster** on the same day. Measured in the whole page with the real model and a drawn hand as the camera's
  picture: 30 pictures a second with one hand, each understood after 33 ms (before: 10 to 12, after 72 ms), and 17 with two
  hands (before: 10). The page keeps its 60 frames. The graphics card is faster only as long as it has nothing to draw.
  A palm held still opened the commands, in Chrome and in Firefox. How fast it is in a Firefox that draws with the
  graphics card was not measured.
- On a laptop that holds itself back to 400 MHz, 3 pictures a second are left, and the page says that this is too slow
  for signs.

## Live sight (2026-12-24, late evening)

Argus can watch the screen while the user works, so that "What is this?" is enough of a question.

**Works, seen on an invisible desktop with the real DeepSeek:**

- With live sight on, “Bu nima?” was answered with the file under the mouse, and “Hozirgina nima qildim?” with the file
  that had just been opened, after 2.5 seconds.
- Asked to show how a folder is made, it drew a line around the menu. After the click it showed the entry in the menu,
  then the field for the name, and at the end it saw by itself that the folder was there.
- The same task, closing a window and writing a line into a file, took 23 seconds until it was saved, and then 10: several
  steps go in one call, and after each of them the model is shown what there is.
- A look takes 0.08 seconds instead of 0.24 to 0.66, a click 0.7 instead of 1.1 to 1.7, Escape 0.34 instead of 1.
- The sign on the screen ends it, and the page says why it has ended.

**Found and corrected:** reading the names of buttons right before pressing a key could make GTK 3 programs fall over
(four times out of four in an editor). A window that is only flat, like an entry in a menu, was marked with a small square
in its middle. A change of nothing but the colour was not noticed.

**Limits:** DeepSeek takes pictures and no video, so it sees the moments in which something has changed. Each turn of the
model still takes two to four seconds. It does not begin before the user has finished speaking.

**Not verified:** a real desktop with KDE, where programs do not tell the names of their buttons until that
is switched on; live sight while talking with a real microphone.

## Always allowed (2026-12-24, at midnight)

None of the levels under **Security** let Argus do risky work without a question, and the name of one misled: "Never asks"
meant that risks are left out. It is called "Leaves out risks" now, and "Always allowed" is new, for everything or for one
of six kinds of things alone.

- Seen in the trial copy with DeepSeek: deleting a file was asked about, "Always allow" named what it covers and wanted
  Creator Mode, and the second file was deleted without a question. The same with commands: `touch` was allowed for good,
  the `rm` after it was still asked about, because it deletes for good, and `mkdir` ran at once. With everything allowed
  `rm` ran at once too. One press took it all back, without Creator Mode, and the next `rm` was asked about again.
- Commands that go to addresses nobody had named, after something was read from the network, need two kinds. The question
  offers both at once.
- **Not verified:** weighty buttons and the system on a real desktop, and the window for the password.

## Full control, second version (2026-12-24, late evening)

In the first version Argus saw no network at all, could only look at a terminal, and told the user what to type. That is not
what "full control" says. Since then:

- **Commands see the real network and the real system.** What only looks runs at once, what changes something is asked
  about, and the administrator's part goes through the password window of the system.
- **Terminals and the settings of the system can be used.** Each line is judged like a command.
- **It shows where something is**, with a line and a few words on the screen (`point_out`).
- **Escape, pressed twice, stops it**, and the pointer moves so that one can follow it, in three speeds.
- **Small local models can run commands and open programs too.** Before, they could only say how it is done.
- **Tried in the trial copy.** With the local 4B model: the state of the network, and a scan of one port of this computer,
  without a question. With DeepSeek-V4.1-Flash: pointing at "Save As", a command in a terminal after one question,
  installing a program (asked, and refused on purpose), and searching a word through the menu of an editor.
- **Found that way, and corrected:** the sign on the screen had always been in English; the slowly moving pointer opened
  the menu beside the right one; "not there" was shown as a failure; a second look at a terminal counted as a repetition.
- **Limits:** without live sight, Argus looks at the screen step by step, and each step takes one to three seconds. It runs
  on Linux with X11, not on macOS or Windows.
- **Not verified:** the real password window (the tests use another program in its place, because only the user types
  passwords); Escape on a real keyboard, apart from telling the keyboards apart; the settings of KDE.

## The hand as the mouse of the computer, and full control (2026-12-24, evening)

The first version was tried in front of a real camera and was incomplete. Since then:

- **Thumb and index finger are the left button in every program**, thumb and middle finger pull the page along. Tried with
  a drawn hand as the camera's picture and the real model, on an invisible desktop with real programs: a folder opened with
  two pinches, text scrolled, a window was dragged, and went back to its place when the hand was lost.
- **Measured on drawn hands:** a pinch counts once in 41 of 43 cases (23 of 40 before, in another set), the middle one in
  29 of 32, two quick ones as two in 26 of 28 (10 before). Three of four clicks land exactly where the finger pointed, nine
  of ten within 6 points on 1920 x 1080 (before: 222).
- **Full control** with one button, and back with another. Tried in the trial copy with a model on this computer: it read a
  file in the home folder without asking and could not open a wallet. It emptied a file that it should have deleted, and
  nobody was asked. That is refused now.
- **Not verified:** the new version with a real hand, and on a real desktop. KDE does not tell the names of buttons until
  the user turns that on under Computer. Until then Argus works from the picture, and in browsers asks before each click.

## State after phase 11 (2026-12-24)

- **Security:** see [SECURITY.md](SECURITY.md).
- **Speed**, measured in Chrome on the graphics unit of the processor (AMD Radeon), 1600×900: the first picture after 0.07
  to 0.14 s, 60 frames per second on all pages that were measured, also with four 3D objects, and 12 to 24 MB of
  memory for the page's own data. With 40,000 messages in 2,000 conversations and 5,000 memories, every answer of the
  server takes less than 0.1 s. At rest the server uses 0.2 % of one processor core and 130 MB.
- **Without a graphics card** the core is drawn flat, unless a quality is chosen in the settings.
- **Accessibility:** all pages pass axe-core with the rules of WCAG 2.2 AA, at 1440 and 390 pixels, in Uzbek and Russian.
  A test does the same for names and roles after each change. The contrast of all text colours on all surfaces is at least
  4.5 to 1.
- **No Tauri.** It would add a second browser engine (WebKitGTK), in which 3D, WebAssembly, camera and microphone would
  all have to be tried again, and Rust to build it, for a window that the browser already gives. Instead there is an entry
  for the menu of applications, which the user can add with a command.

## State after phase 10 (2026-12-24)

- Panels around the core that turn towards the middle; moving, resizing and tidying up with mouse and keyboard; guides
  that snap; twelve panels at most, one at a time on a phone.
- Conversation, current work, notes, sources; ten solids with formulas and hidden edges; own STL, OBJ and GLB files.
- Layouts under a name, on the server and in its backups.
- Tried in the browser with three files made for it, a conversation with the local model, and in high contrast.
- Two hands that turn and enlarge an object were tried with invented hands in tests only.

## State after phase 9 (2026-12-24)

- Reading the windows, the names of buttons and fields, and a picture of the screen; opening programs; clicking,
  dragging, typing, scrolling and shortcuts, each looked at again afterwards; commands with the user's rights.
- Three tasks with the real DeepSeek, among them an entry in an editor and a sum in a calculator.
- All of it on an invisible desktop of its own with invented files. On a real desktop (KDE on X11) the reading was tried,
  not the clicking. There, programs made with Qt tell the names of their buttons only after "Tell names" was
  turned on under Computer.
- Dragging was added later on the same day, and tried there with a slider, something dropped into something else, a
  selection in an editor and a file that went into a folder. It stays inside one window. In a file manager the user is asked
  each time.
- Not built: dragging from one window to another, Wayland beyond the picture that the browser shares.
- The local 4B model was not tried with the screen.

## State after phase 8 (2026-12-24)

- Pointer, pinch, drag, six gestures with a choice of what they do, calibration, dead zone, dwell, two hands, and turning
  the camera off with one key.
- Tried with invented hands in the browser. The real program for finding hands starts under Argus's rules for the page,
  but its model has not been downloaded, so **no real hand has been seen yet**.

## State after phase 6 (2026-12-24)

### Works, seen in the browser with the real DeepSeek

- **Skills:** made from an example, by hand, and by Argus itself, which wrote a program, corrected it after a failed test
  and proposed it. Tested, turned on, used in a conversation with right numbers, a new version, and back again.
- **Proposals:** three failures of the same kind were noticed. Asked about them, DeepSeek proposed a rule where a rule was
  enough, and a change to the program where the assistant cannot do something (5 of 5 invented cases made sense).
- **Changes to its own code**, in a copy of the whole project; in the project itself nothing has been changed this way
  yet. DeepSeek wrote two real changes: the number of conversations above their list (14 files), and a shorter text in
  three languages. The first was installed and kept. Into the second a fault was put on purpose, which all tests let
  through: the former version was back after 2 seconds, and DeepSeek found the fault, removed it and wrote a test for it.
- **The way back:** a version that nobody confirmed was gone after three minutes. Going back at once, and to an older
  version from the list, work too. After a `kill -9` of the supervisor no server is left behind.
- When a file is not there, Argus is told which files have a similar name, so it need not guess twice.

### Known limits of the second half of phase 6

- Programs of skills have Python's own library, NumPy and Pillow, and never the internet. A guide is judged by a model,
  which can be wrong, so the page shows its answer and its reason.
- Only what happened in the last 30 days is counted for proposals, and a local model often gives none that is usable.
- The local 4B model often answers a command in plain words with "unclear". DeepSeek understood 8 of 8.
- Changes to the code cannot add dependencies or change the format of the database. They need a model with a large
  context, and each installation starts the server again, which takes a few seconds.

## State after the first half of phase 6 (2026-12-24)

### Works, seen in the browser with the real DeepSeek, and checked on the disk

- Reading, writing, changing, moving, copying and deleting files in opened folders; calculating; looking things up;
  opening pages; writing and running programs; searching the library, memory and earlier conversations.
- Tasks of up to 21 steps with a plan: sorting a table into five files and checking the sums with a program, a report
  with limits, joining files and deleting the old ones, a question answered from two pages with numbers.
- Asking before deleting, with all paths; saying no with a reason, which the assistant follows; taking everything back.
- Adding words while it works, a pause, stopping. A question that waits elsewhere is announced on every page.
- Tasks, the Command Center and the history under Security show the same steps, with what was found afterwards.
- Phone width, and Russian and English texts at that width.
- With a 4B model on this computer: simple tasks with one or two files, in 15 to 40 seconds.

### Known limits of the first half of phase 6

- Without a SearXNG of the user's own, only Wikipedia can be searched. Pages can be opened by address.
- Links that a page contains are followed without a question, at most 10 pages of one site for an answer.
- Searching in files does not look into PDF and Word files, and it reads no pictures.
- Small local models get 9 of the 18 tools and no plan. They now and then claim to have changed a file that exists
  without having done so. Only files that are not there can be noticed; the list of steps says what was done.
- A program can see the name of the home folder. `data/work/` and `data/kept/` are not in the backups.
- Taking back works for files, not for what was sent to a site.

## State of the Learning Center (2026-12-23)

### Works, seen in the browser with the real DeepSeek

- PDF, EPUB, Word, slides, text, Markdown, code and ZIP archives; web pages and the pages below one; the user's own
  explanations and corrections; pictures and scans; recordings and videos; the words of YouTube videos.
- A video becomes a lesson: sound, the slides at their moments, and the text that follows what is said. A number in an
  answer leads to the minute.
- Studying, approving, editing, merging, renaming and deleting; subjects and topics; contradictions between sources.
- Tests with a choice, a short answer or an exercise, for the user and for Argus itself.
- What could not be read is named with its reason. Asked about it, Argus says that it does not know it.
- What the page offers depends on what this computer has, and it says what is missing.
- Firefox 153 as well: sound, slides, keyboard, three languages, wide and narrow windows.

### Built, but tried only with stand-ins

- Search by meaning with a large library. With `embeddinggemma:300m` and 13 passages, 10 of 22 questions in other words
  or another language find their passage, and none by words alone; 5 instead of 3 of 40 unrelated questions bring one
  that does not help. Uzbek is its weak side. The two other models were not tried.
- Sound and pictures of a YouTube video without usable captions. The same path works for video files.
- GitHub projects: read from an archive made for the tests, not from a real project.
- Scanned pages: with pages made for the tests.

### Known limits of the Learning Center

- Speech was tried with computer voices only, in three languages. How well natural Uzbek is written down is not known.
  Names and numbers can be misheard, and the page says so.
- One language per recording. An hour takes about 11 to 13 minutes, on the processor.
- The original of a recording is not kept, only its sound and pictures. Of a YouTube video only words and pictures.
- Pictures inside web pages are counted as not seen. YouTube playlists and live videos cannot be added.
- Without an embedding model, a question in another language finds a source only after it was studied, and
  contradictions between sources in different languages are not found.
- The local model studies only in the language of the source, copies whole sentences, and cannot see pictures.
- Models can misread letters in pictures, and the solutions of exercises are written by a model. Both are said on the
  page.
- Not tried: Safari.

## State after phase 5 (2026-12-23)

### Works, seen in the browser with the real DeepSeek

- Memory: adding, changing, pausing, deleting, searching; categories, importance, an end date, "only on this
  computer"; former texts; contradictions; a map; export and import, also of lists from other programs.
- Learning in a conversation: a suggestion below the answer, or by itself if chosen; taking it back; conversations
  that neither use nor add to the memory; a note about a whole conversation.
- Every answer shows which memories and passages it was given, and how many were held back.
- Creator Mode: rules, character, passphrase, commands in plain words with a plan to accept, a journal with undo.
- Backups by day and by hand, going back to one, and an export of everything without the key.
- An existing database was moved to the new format, with a copy made first.

### Known limits of phase 5

- Memories are found by words, not by meaning. A question that shares neither a word nor a known neighbour with one
  does not find it. Phase 6 gives the model a search of its own.
- After "from now on, answer briefly", the assistant sometimes promises a note although one exists already.
- If a rule asks for sources, DeepSeek now and then writes a number such as [1] where there is no source. Numbers
  that lead nowhere are shown as plain text.
- The small local model finds fewer things worth remembering, and needs about 14 seconds for each look.

## State after phases 3 and 4 (2026-12-22)

### Works, seen in the browser with a real local model

- Asking, reading along while the answer is written, stopping, answering again, editing a question, and moving
  between versions. Reloading or leaving the page does not interrupt an answer.
- Attaching text, code, PDF, Word files and pictures by button, paste or drop. Damaged and unsuitable files say why.
- The list of conversations: groups, pins, archive, renaming, saving as a file, deleting, and search in all messages.
- Choosing a model and how much it thinks, seeing whether a conversation leaves this computer, and how full its
  context is.
- Failures say what happened and offer what helps: try again, a local model, or the settings.
- The Command Center shows running answers, connections, tokens as counted by the providers, and recent failures.
- The production build, served by the server itself; keyboard only; high contrast; reduced motion; phone and tablet
  widths; all three languages.
- Firefox 153, driven by a script without a window: the main paths, phone width, all three languages, no WebGL,
  and a graphics context that is lost and comes back. Its microphone test ran with a made-up tone.

### Known limits

- The local 4B model answers in the right language, but its Uzbek is weak and it states wrong facts with confidence.
  When a question in Uzbek was about a Russian line in a document, it said that nothing was there, or named the
  wrong person, although it had the whole text. Asked in Russian or English, it found the answer.
- No model on this computer can see pictures. DeepSeek's Flash can, and read a receipt correctly; the Pro model
  cannot, and Argus says so before sending.
- A scanned PDF attached to a message cannot be read, only one in the Learning Center. Of other files, those with
  plain text can be attached.
- Not checked yet: the real microphone, and Safari.
- Uzbek and Russian texts need a read-through by a native speaker.

## Still to be tried by a person

- **Phase 7:** natural speech at a real microphone in each language, and how the natural voices sound.
- **Phase 8:** hands in front of a real camera, and the face after its file (3.6 MB from Google) was fetched with the button.
- **Phase 9:** using programs on a real desktop, and the password window of the system.
