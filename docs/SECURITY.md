# Security

**In a fresh Argus, the Learning Center, skills and Creator Mode are off.** `ARGUS_EXTRAS=on` in `.env` turns them on. Without it,
the server answers 404 at their addresses and leaves their tools away from the model. The lock before the permissions is
the same in both: where this document says Creator Mode, a Argus without the extras says that the permissions are unlocked.

What Argus protects, from whom, how, and what is left over. Last gone through on 2026-12-24 (phase 11).

## What is worth protecting

1. The user's files, programs and accounts on this computer.
2. What Argus itself knows: conversations, memories, sources, the journal.
3. The key of the model provider, and the money behind it.
4. The rules that hold Argus back.

## Full control

One button opens the user's home folder for reading and changing, the screen, all programs that may be used at all,
terminals, the settings of the system, and commands with the real network. It needs Creator Mode and the user's own hand
on the screen. Taking it back needs nothing.

- **Not asked:** reading and changing files; using programs; reading the internet; commands that are known to only look
  (`agent/looking.py`), such as `ip`, `nmcli`, `ping`, `ps`, `journalctl`, `git log`, and `nmap` in the home network.
  These run with everything read-only. Any other command that asks for nothing more runs closed: nothing to write to, no
  network, no way to other programs. Then it does not matter what it does.
- **Still asked each time:** deleting; buttons that send, buy, delete or confirm, by their names; in browsers, mail and
  messengers also what has no name, Enter outside of a search, and addresses nobody gave; files with passwords or keys for
  a model on the internet; changing files after reading the internet; commands that delete for good, send something
  away, install or end programs, change settings, need the administrator, or test how well a network or a computer is
  protected; changes in the settings of the system.
- **Asked once for an answer:** ordinary commands that change something, also when they are typed into a terminal.
- **Not asked any more once the user has allowed it for good** (`Permissions.always`, in Creator Mode, each kind alone):
  commands, changing and deleting files, deleting for good, sending something to the internet, weighty buttons, and
  changing the system. A step is only done without a question if every reason to ask is covered; a command that hides what
  it does needs all kinds that a command can be of. This also holds after Argus has read something from the internet, which
  the page says at the switch: then only the model itself stands between a page and such a step. The model is told what is
  no longer asked, and to do it only for what the user's own words ask for. **Never covered:** passwords and keys, what is
  private, tests of the protection of a network or a computer, folders where nothing may be changed, and tools that are
  set to "Ask me". It ends with full control and with every change of the level, it stands in the journal, and each step
  done that way says so.
- **The administrator:** the user sees the command, and then types the password into the window of the system itself
  (`pkexec`). Argus never sees that window or the password, and does not keep the right.
- **Still closed:** password managers, windows that ask for a password, files of wallets and keys (by their names), Argus's
  own files and window, the Claude app (there somebody else asks the user for permission), and commands that wipe disks,
  change accounts and passwords, or go around Argus's own rules.
- **Folders opened by themselves** keep their own rules, also when the home folder around them is open.
- **What is left over:** names and contents of files, what commands say, and pictures of the screen go to the provider
  without another question. Lines that look like a password or a key are left out, but only if they look like one. A
  button that sends something under a harmless name is not recognised. Changes to files can be taken back for 60 days;
  clicks in programs and what a command changes cannot.

## Live sight

The user switches it on with the eye beside the field for writing. It needs the permission to look at the screen, and
Argus cannot switch it on by itself.

- **What it sees:** the window in front of the user, never the ones that are hidden from it anyway, such as password
  managers. It also notices when the user clicks or types, but not what.
- **What is kept:** at most six pictures of the last three minutes, in memory only. They are gone when it ends.
- **What is sent:** nothing, until the user says something. Then the model gets how the window looks now and at most two
  earlier pictures, without another question.
- **How it ends:** by the eye, by the sign that is on the screen all the time, when the page is closed, the screen is
  locked, the permission is taken back, another page takes over, or nobody has said anything for 30 minutes.

## Who could do harm, and what stops them

| From | What they could try | What stops them |
|---|---|---|
| Another website in the browser | Send requests to `127.0.0.1` | The address, the origin and `sec-fetch-site` must be Argus's own, and every change needs the header `x-argus`, which other sites cannot send. A test walks through all addresses and tries each one without it |
| Another computer | Connect over the network | The server listens on this computer only. A name that is made to point here is refused |
| Another user of this computer, a container | Connect locally | The kernel knows who owns the other end of a connection. Only the user who started the server gets an answer |
| Text in a page, file, picture or on the screen | Give the model orders | It is marked as material. What counts is that no order can go further than the permissions, which the server checks and no model can change |
| The model itself, wrong or misled | Delete, send, buy, change rules | Deleting, addresses nobody gave it, commands, mouse and keyboard ask the user each time, unless they have given full control (above). Commands of the administrator are refused without it. Loosening a rule needs Creator Mode, whose mark exists only in the open page |
| A program that the model wrote | Read files, reach the internet, use up the computer | It runs in bubblewrap: no network, no home folder, limits for memory, time, size and processes |
| A broken or hostile file | Take over the program that reads it | PDF, Office files, pictures, sound and video are read in the same isolation |
| A page that is fetched | Lead to a device in the home network | Every address, also after each redirection, is looked up and must be public, and the connection goes to exactly the checked one |
| A 3D file with links in it | Load something from elsewhere | The page may only talk to its own server |
| Somebody in the room, or a television | Say yes to a step | Permission is only given on the screen. By voice nothing can be allowed or loosened |
| A page that listens in secret | Record what is said near the computer | The microphone is on only between the user's click and its end, with a sign in the upper corner that also turns it off, and goes off by itself after silence. Sound goes to this computer's own program, which has no network, and is forgotten |
| A click that the assistant makes | Allow itself something in Argus's own window | Argus's window is closed to it. For two seconds after its hands have moved, nothing can be loosened |

What happened is in the journal, which can only be added to. A stop button ends everything at once. Screen, mouse and
commands are off until the user turns them on, and so are camera and microphone.

## What was checked in phase 11

- All addresses of the server, by a test that also finds new ones: none of those that change something answers another
  page; all that belong to the creator refuse without Creator Mode; odd names (`../../.env`, a zero byte, 300
  letters, SQL) lead nowhere; nothing falls over.
- Data and key can be read by the user only (`700` and `600`).
- Libraries: `npm audit` finds nothing. `uv audit` finds CVE-2026-137940 in Pillow, for which there is no new version
  yet. It concerns `ImageMath`, which Argus does not use, and pictures are opened in isolation.
- The code for isolation, permissions, commands, fetching and serving files was read again.
- What changes of Argus's own code are tested with runs all tests in isolation. It had stopped working with the
  tests of phase 9, and works again.

## What is left over

- **A command that you allow runs with your rights.** You see every word of it, and Argus cannot allow it by itself. But
  what such a command starts or leaves running could do whatever you can, also move the mouse. What it leaves running
  beside itself cannot ask this server for anything; what it starts through `systemd-run` could. Read before you allow.
- **While Argus uses the mouse or watches the screen, it is told of every key that is pressed**, in whichever program. X11 has
  no other way to notice Escape without taking it away from the others. It only looks whether the key is Escape, and keeps
  nothing.
- **A model on the internet reads what you send it.** Argus shows a cloud beside such a model, keeps back what you marked
  as private, and asks before it shows such a model your screen.
- **Words may be misheard.** What was understood stands in the conversation, and can be read before a step is allowed.
- **A model can be wrong with confidence**, also about what it has done. The list of steps comes from the server, not
  from the model.
- **The development server** (`npm run dev`) passes requests on as the user who started it, so on a computer with several
  users it should not be left running.
- Backups and exports are not encrypted. Whoever can read your home folder can read them.
