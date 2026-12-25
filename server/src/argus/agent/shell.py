"""A tool that runs commands of the shell.

Usually there are two ways. Apart: in the same closed place as programs that a model has written, without the internet
and with copies of the files that it names. Or on the real computer with the user's own rights: then the user is
asked, and sees the command to the letter.

With full control, a command that only looks at something runs on the real computer without a question. That does not
rest on what it says about itself. Either all of it is known to look (`looking.targets`), or the kernel lets it write
nowhere, end nothing and reach neither a network nor another program (`sandbox.Reach`). Whatever changes something is
asked about, and what needs the administrator as well: then the system itself asks for the user's password, in a
window that is closed to the assistant.

Argus's own files, the user's keys and private folders stay out of sight, and this server answers to no command.
"""

import asyncio
import os
import re
import shlex
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field

from .. import sandbox
from ..credentials import holds_secret
from ..desktop.bridge import Desktop
from ..errors import AppError, ErrorCode
from ..files.plain import decode_text
from ..schemas import Reason
from .code import Outside, Runner, copies
from .files import FileName
from .looking import Target, begins_with, goes_elsewhere, is_light, names_hidden, needs_more, targets
from .places import OWN_LABEL, Folder, Places, Spot, shown
from .tools import Arguments, Prepared, Result, Tool, Work
from .web import addresses_in, reasons_for

SECONDS = 120
#: Installing something takes longer, and so does looking for the password.
LONG_SECONDS = 600

#: They need the administrator.
_ADMIN = begins_with("sudo doas pkexec mount umount")
#: They wipe disks, or change who may use this computer. A "yes" in a hurry must not be enough for that.
_NEVER = begins_with(
    r"sudoedit su run0 kdesu gksu init telinit mkfs(?:\.\w+)? fdisk sfdisk cfdisk parted wipefs cryptsetup passwd "
    r"chpasswd visudo useradd userdel usermod groupadd chroot insmod rmmod modprobe"
)
_WIPES = re.compile(r"\bof=/dev/(?!null\b)|>\s*/dev/(?:sd|nvme|vd|hd|mmcblk|mapper)|\brm\s+(?:-\S+\s+)*/\*?(?:\s|$)")
_POWER = re.compile(
    rf"\b(?:systemctl|loginctl)\s+(?:\S+\s+)*?(?:poweroff|reboot|halt|suspend|hibernate|terminate\S*)\b"
    rf"|{begins_with('shutdown reboot poweroff halt').pattern}"
)
_DELETES = re.compile(
    rf"{begins_with('rm rmdir shred unlink truncate dd').pattern}|\s-delete\b|\bgit\s+(?:clean|reset\s+--hard)\b"
    r"|\bgio\s+trash\b"
)
#: They can send something to somebody.
_SENDS = re.compile(
    rf"{begins_with('ssh scp sftp rsync ftp lftp tftp nc ncat netcat socat telnet mail mutt sendmail msmtp').pattern}"
    rf"|{begins_with('swaks kdeconnect-cli ngrok cloudflared rclone gh glab twine').pattern}"
    r"|\bcurl\b[^|;&\n]*\s(?:-[a-zA-Z]*[dFTX]|--(?:data|form|upload|json|request|post))"
    r"|\bwget\b[^|;&\n]*\s--(?:post|method|body)|\bgit\s+(?:\S+\s+)*?push\b"
    r"|\b(?:docker|podman|npm|pnpm|yarn|cargo)\s+(?:push|publish)\b|\bhttp\.server\b|/dev/(?:tcp|udp)/"
)
_CHANGE = begins_with(
    "service crontab at batch kill pkill killall xkill chattr setfacl rfkill dconf kwriteconfig5 kwriteconfig6 "
    "busctl gdbus dbus-send qdbus qdbus6 xdotool ydotool wmctrl xinput xmodmap setxkbmap virsh systemd-run ufw "
    "xdg-open bluetoothctl"
)
#: They install or end programs, or change settings. Those that also look have to say that they do.
_SYSTEM = re.compile(
    r"\b(?:apt|apt-get|aptitude|dpkg|snap|flatpak|pip3?|pipx|uv|npm|pnpm|yarn|cargo|gem|go|dnf|pacman|brew)\s+"
    r"(?:-\S+\s+)*(?:install|remove|purge|upgrade|full-upgrade|dist-upgrade|update|autoremove|add|uninstall|sync|"
    r"get|-i|-r|-P)\b"
    rf"|{_CHANGE.pattern}"
    r"|\bsystemctl\b(?!\s+(?:-\S+\s+)*(?:status|is-\S+|list-\S+|show|cat)\b)"
    r"|\b(?:docker|podman)\b(?!\s+(?:ps|images|logs|inspect|version|info|stats|port|top)\b)"
    r"|\bgsettings\s+(?:set|reset)|\bnmcli\b[^|;&\n]*\s(?:up|down|add|modify|edit|delete|connect|disconnect|on|off|"
    r"hotspot|import|reload|reapply|set)\b"
)
#: They try to get into something, or listen to what others send. They have their place in the user's own network.
_ATTACKS = begins_with(
    "masscan nikto sqlmap hydra medusa ncrack aircrack-ng airodump-ng aireplay-ng airmon-ng reaver bully wash wifite "
    "bettercap ettercap arpspoof dsniff responder msfconsole msfvenom gobuster ffuf feroxbuster dirb wpscan john "
    "hashcat hping3 tcpdump tshark dumpcap mdk4 hcxdumptool nmap zmap rustscan arp-scan netdiscover"
)
#: They say the password of the wireless network, or of something else.
_TELLS = re.compile(r"show-password|--show-secrets|\bnmcli\s+(?:\S+\s+)*-s\b|\bpsk\b|\bsecret-tool\b|\bprintenv\b")
#: What a command does cannot be seen from it.
_VEILED = re.compile(
    r"\beval\b|\|\s*(?:\S*/)?(?:ba|z|da|k)?sh\b|\|\s*(?:\S*/)?(?:python|perl|ruby|node)[\d.]*\s*-?\s*(?:$|[|;&\n])"
    r"|\bbase(?:64|32)\s+(?:-\w*d|--decode)|\bxxd\s+-\w*r|\$'|\w(?:''|\"\")\w|\\x[0-9a-f]{2}|(?:\bsource|\s\.)\s+<\("
)
#: What another program knows, or everything that it sees. That would be a way around what is hidden here.
_AROUND = re.compile(r"/proc/[^\s/]+/(?:task/[^\s/]+/)?(?:root|cwd|environ|mem|fd|map_files|exe)\b")
_ABOUT = r"(?:pid|ppid|comm|%cpu|%mem|rss|etime|stat)"
#: Commands that only say something about the computer, with everything that may stand after them.
_FACTS = {
    "cal": r"",
    "date": r"",
    "df": r"(?: -[hTil]+)?(?: /| ~)?",
    "free": r"(?: -[hmgt]+)?",
    "locale": r"",
    "lsblk": r"",
    "lscpu": r"",
    "lspci": r"(?: -[vnk]+)?",
    "lsusb": r"(?: -t)?",
    "nproc": r"",
    "nvidia-smi": r"",
    # Without what the programs were started with: that says a lot about the user.
    "ps": rf" -eo {_ABOUT}(?:,{_ABOUT})*(?: --sort=[-+]?%?\w+)?",
    "sensors": r"",
    "timedatectl": r"",
    "uname": r"(?: -[srvmpio]+)?",
    "upower": r" -d",
    "uptime": r"(?: -[ps])?",
    "xrandr": r"(?: --query)?",
}
_FACT = re.compile(rf"(?:{'|'.join(name + rest for name, rest in _FACTS.items())})(?: \| head(?: -n)? ?-?\d{{1,3}})?")
#: What nobody but the user needs, in their home.
_KEYS = (".gnupg", ".password-store", ".local/share/keyrings", ".local/share/kwalletd", ".local/share/kwalletd6")
_SSH = re.compile(r"\b(?:ssh|scp|sftp|rsync|git)\b")
_SUDO = re.compile(r"(?<![\w./-])(?:sudo|doas|pkexec)\s+(?:-[nEHSbk]+\s+)*")
_SYSTEM_PROGRAMS = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


class Command(Arguments):
    command: Annotated[str, Field(min_length=1, max_length=4000)]
    where: Annotated[
        Literal["apart", "computer"],
        Field(description="apart: only with copies of the files. computer: with the user's rights, if they agree"),
    ] = "apart"
    files: list[FileName] = Field(
        default_factory=list,
        max_length=10,
        description="Files that it needs from the folders that you can use. Copies of them lie beside it",
    )
    internet: Annotated[
        bool, Field(description="Only with computer: whether it needs the internet or the home network")
    ] = False


class FreeCommand(Arguments):
    """The same with full control."""

    # A model may repeat what it has written before the user gave that.
    model_config = ConfigDict(extra="ignore")

    command: Annotated[str, Field(min_length=1, max_length=4000)]
    files: list[FileName] = Field(
        default_factory=list, max_length=10, description="Files of which copies should lie beside it"
    )
    changes: Annotated[
        bool, Field(description="Whether it changes, starts or ends anything outside of its own folder")
    ] = False
    admin: Annotated[bool, Field(description="Whether it needs the administrator")] = False


@dataclass(frozen=True, slots=True)
class Examined:
    kind: Literal["fact", "usual"]
    reasons: tuple[Reason, ...] = ()
    #: Whether the system has to ask for the user's password first.
    admin: bool = False


def examine(command: str, *, full: bool = False) -> Examined:
    """How much care a command needs. Raises `AppError` for those that are the user's alone.

    `full`: the user has given full control. Then the administrator's commands can be run too, if they agree.
    """
    if _FACT.fullmatch(" ".join(command.split())):
        return Examined("fact")
    if _AROUND.search(command):
        raise AppError(403, ErrorCode.PROTECTED, "What other programs know and see is closed to commands.")
    if not full and (_ADMIN.search(command) or _NEVER.search(command) or _POWER.search(command)):
        raise AppError(
            403,
            ErrorCode.PROTECTED,
            "Commands of the administrator, and those that end the session, are up to the user. Tell them the "
            "command, and that they can run it in a terminal themselves.",
        )
    if _NEVER.search(command) or _WIPES.search(command):
        raise AppError(
            403,
            ErrorCode.PROTECTED,
            "Wiping disks, and changing accounts and passwords, is up to the user, also with full control. Tell them "
            "the command, and that they can run it in a terminal themselves.",
        )
    kinds: list[tuple[Reason, bool]] = [
        ("erases", _DELETES.search(command) is not None),
        ("network", _SENDS.search(command) is not None),
        ("system", (_SYSTEM.search(command) or _POWER.search(command)) is not None),
        ("attack", _ATTACKS.search(command) is not None),
        ("secret", _TELLS.search(command) is not None),
        ("weighty", _VEILED.search(command) is not None),
    ]
    # Everybody may ask which disks are mounted, for example.
    admin = _ADMIN.search(command) is not None and targets(command) is None
    return Examined("usual", tuple(reason for reason, there in kinds if there), admin)


def _of_targets(work: Work, goes: Iterable[Target]) -> list[Reason]:
    """What speaks against going there without a question."""
    reasons: list[Reason] = []
    for one in goes:
        if one.scanned and not one.at_home:
            reasons.append("attack")
        if one.telling and reasons_for(work, one.whole, count=False):
            reasons.append("address")
    return reasons


def shell_tool(runner: Runner, places: Places, desktop: Desktop, own_files: Sequence[Path]) -> Tool[Any]:
    """`own_files` are Argus's data and its keys."""

    def kept_from(work: Work, command: str, *, asked: bool) -> tuple[list[Path], bool]:
        """What a command must not see, and whether all of it was found."""
        private = [folder.path for folder in work.folders if folder.local_only and not work.model.local]
        if asked:
            home = Path.home()
            keys = [home / name for name in (*_KEYS, *(() if _SSH.search(command) else (".ssh",)))]
            return [path for path in (*own_files, *keys, *private) if path.exists()], True
        # Nobody is asked about this one. So it sees no more than the page about full control says.
        hidden = [
            Path(entry.path)
            for root in {Path.home(), places.home}
            if root.is_dir()
            for entry in os.scandir(root)
            if entry.name.startswith(".") and not entry.is_symlink()
        ]
        files, complete = places.key_files()
        # The last one leads to other programs, to their windows, and to what keeps passwords.
        return [path for path in (*own_files, *hidden, *private, *files, _OF_SESSION) if path.exists()], complete

    async def at_computer(
        work: Work,
        command: str,
        spots: Sequence[Spot],
        reach: sandbox.Reach,
        *,
        network: bool,
        seconds: int = SECONDS,
        note: str = "",
    ) -> tuple[Prepared, bool]:
        """A command that runs on the real computer, and whether everything was found that it must not see."""
        asked = reach in ("files", "programs")

        def look() -> tuple[list[Path], bool, str]:
            kept, complete = kept_from(work, command, asked=asked)
            scripts = "".join(
                f"\n\n# ---- {shown(path)} ----\n{text}"
                for path in dict.fromkeys([*(spot.path for spot in spots), *_named(command, work.folders)])
                if (text := _script(path))
            )
            return kept, complete, scripts

        kept, complete, scripts = await asyncio.to_thread(look)
        outside = Outside(
            hidden=[path for path in kept if not path.is_dir()],
            emptied=[path for path in kept if path.is_dir()],
            environment=_with_all_programs(desktop.session.environment) if asked else _plain_environment(),
            network=network,
            hand=desktop.hand,
            reach=reach,
        )
        prepared = await runner.prepare(
            work,
            command,
            spots,
            language="shell",
            seconds=seconds,
            outside=outside,
            also_shown=scripts,
            note=note,
        )
        return prepared, complete

    async def run_command(work: Work, wanted: Command) -> Prepared:
        """As long as the user has not given full control."""
        command = wanted.command.strip()
        found = examine(command)
        spots = copies(work, places, wanted.files)
        if wanted.where == "apart" and found.kind != "fact":
            return await runner.prepare(work, command, spots, language="shell", seconds=SECONDS)
        note = _NO_NETWORK if needs_more(command) and not wanted.internet and found.kind != "fact" else ""
        prepared, _ = await at_computer(work, command, spots, "files", network=wanted.internet, note=note)
        if found.kind == "fact":
            return _at_once(prepared)
        reasons = [reason for reason in found.reasons if reason != "network"]
        also: list[Reason] = ["network"] if wanted.internet else []
        return replace(prepared, reasons=list(dict.fromkeys([*prepared.reasons, *reasons, *also])))

    async def run_freely(work: Work, wanted: FreeCommand) -> Prepared:
        """With full control."""
        if work.permissions.autonomy != "full":  # The user has taken it back meanwhile.
            usual = Command(command=wanted.command, where="computer", files=wanted.files, internet=True)
            return await run_command(work, usual)
        command = wanted.command.strip()
        found = examine(command, full=True)
        if wanted.admin or found.admin:
            return await as_administrator(work, command, found)
        spots = copies(work, places, wanted.files)
        if found.kind == "fact" or is_light(command):
            prepared, _ = await at_computer(work, command, spots, "programs", network=False)
            return _at_once(prepared)
        goes = targets(command)
        if goes is None:
            goes, reasons = goes_elsewhere(command), list(found.reasons)
            closed = not (reasons or wanted.changes or needs_more(command) or names_hidden(command))
            closed = closed and sandbox.can_close()
            reasons += _of_targets(work, goes)
        else:
            # Every part of it is known, so nothing has to be guessed from its words but this.
            closed, reasons = False, [reason for reason in found.reasons if reason == "secret"]
            reasons += _of_targets(work, goes)
            if not reasons and not names_hidden(command):
                prepared, complete = await at_computer(work, command, spots, "looks", network=True)
                kept: list[Reason] = [] if complete else ["secret"]
                act = _told(work, prepared.act, goes, kept)
                return replace(_at_once(prepared), act=act, reasons=kept, leaves=bool(goes))
        if closed:
            prepared, complete = await at_computer(work, command, spots, "closed", network=False, note=_CLOSED)
            kept = [] if complete else ["secret"]
            return replace(_at_once(prepared), act=_told(work, prepared.act, (), kept), reasons=kept)
        prepared, _ = await at_computer(work, command, spots, "programs", network=True, seconds=LONG_SECONDS)
        if work.influenced:
            reasons.append("influenced")
        return replace(
            prepared,
            act=_told(work, prepared.act, goes, reasons),
            reasons=list(dict.fromkeys([*prepared.reasons, *reasons])),
            # What was allowed before something of others was read does not hold afterwards.
            scope="influenced" if work.influenced else "",
        )

    async def as_administrator(work: Work, command: str, found: Examined) -> Prepared:
        if not sandbox.has_administrator():
            raise AppError(503, ErrorCode.PROTECTED, "pkexec is missing, which asks the user for their password.")
        environment = desktop.session.environment
        outside = Outside([], [], environment, network=True, hand=desktop.hand, admin=True)
        prepared = await runner.prepare(
            work,
            _SUDO.sub("", command),
            [],
            language="shell",
            seconds=LONG_SECONDS,
            outside=outside,
            note=_AS_ADMINISTRATOR,
        )
        reasons = list(dict.fromkeys([*prepared.reasons, "admin", *found.reasons]))
        return replace(prepared, act=_told(work, prepared.act, (), reasons), reasons=reasons)

    return Tool(
        name="run_command",
        effect="command",
        also="run",
        arguments=Command,
        description=f"""Run a command of the bash shell. Usually apart from everything else: no internet, no files but
        copies of those you name, and what it writes is kept in {OWN_LABEL}/. Use that for programs like ffmpeg,
        git, sort or pdftotext. With where=computer it runs on the real computer with the user's rights: only for what
        needs the system itself. The user sees that command and is asked, so write all of it into the command. It
        cannot become the administrator. What only tells something about the computer runs at once, exactly like this:
        df -h, free -h, uptime, lscpu, nvidia-smi, sensors, ps -eo pid,comm,%cpu,%mem --sort=-%cpu | head -15. It may
        take {SECONDS} seconds.""",
        about=lambda wanted: wanted.command,
        prepare=run_command,
        seconds=SECONDS + 60,
        with_full_control=Tool(
            name="run_command",
            effect="command",
            also="look",
            arguments=FreeCommand,
            description=f"""Run a command of the bash shell on the user's computer. What only looks at something runs
            at once and with the real network: nmcli, ip, iw, ping, nmap in the home network, curl, ps, systemctl
            status, journalctl, and find, grep, git log or a script of your own over files. Write addresses and values
            out instead of using variables, one simple command after another: then it need not be asked about. What
            changes, installs, starts or ends something needs changes=true, and so do hidden files in the home folder:
            the user sees the command and is asked. What needs the administrator needs admin=true, without sudo: the
            user is asked, and types their password into a window of the system that you never see. Never ask them for
            it, and never tell them to run something that you can run yourself. It begins in an empty folder of its
            own, and what it writes there is kept in {OWN_LABEL}/. It may take {SECONDS} seconds, or {LONG_SECONDS}
            with changes or admin. To leave something running, end with >/dev/null 2>&1 &.""",
            about=lambda wanted: wanted.command,
            prepare=run_freely,
            seconds=LONG_SECONDS + 60,
        ),
    )


_OF_SESSION = Path(f"/run/user/{os.getuid()}")
_NO_NETWORK = "It ran without any network. If it needs one, set internet."
_CLOSED = (
    "It could read files, but change nothing outside of its own folder, and had no network, no devices and no other "
    "programs. Hidden files in the home folder and keys were not there for it. If it needs more, set changes=true."
)
_AS_ADMINISTRATOR = (
    "It ran as the administrator, in their own folder. Code 126 or 127 means that the user has closed the window for "
    "the password, or typed a wrong one. Accept that, and say what is left to do."
)
_LEFT_OUT = "[A line that looks like a password or a key was left out.]"
#: They look like keys, but only say which version or which file it is.
_SUMS = re.compile(r"\b[0-9a-f]{40}\b|^[0-9a-f]{32,128}(?= [ *]\S)")


#: Some systems give nmap more rights than the user has, and tell it to count on them. A command never gets such
#: rights here, and then it would give up instead of doing what everybody may do.
_WITHOUT_RIGHTS = {"BASH_FUNC_nmap%%": '() { command nmap --unprivileged "$@"; }'}


def _plain_environment() -> dict[str, str]:
    """What a program needs to find its way, and nothing of the user's session."""
    user = Path.home().name
    known = {"HOME": str(Path.home()), "USER": user, "LOGNAME": user, "SHELL": "/bin/bash"}
    return _with_all_programs(known)


def _with_all_programs(environment: Mapping[str, str]) -> dict[str, str]:
    """Those of the system are not in everybody's path, although everybody can use many of them."""
    path = [*environment.get("PATH", "").split(":"), *_SYSTEM_PROGRAMS.split(":")]
    return {**environment, **_WITHOUT_RIGHTS, "PATH": ":".join(dict.fromkeys(filter(None, path)))}


def _at_once(prepared: Prepared) -> Prepared:
    return replace(prepared, effect="look", reasons=[], preview=None, leaves=False)


def _told(
    work: Work, act: Callable[[], Awaitable[Result]], goes: Iterable[Target], allowed: Collection[Reason]
) -> Callable[[], Awaitable[Result]]:
    """What a model learns from a command. `allowed`: the reasons that the user has seen before they agreed."""

    async def run() -> Result:
        result = await act()
        if work.model.local:
            # It may have read anything that is only for models on this computer.
            work.private = work.private or any(folder.local_only for folder in work.folders)
        elif "secret" not in allowed:
            lines = result.text.splitlines()
            result = replace(
                result, text="\n".join(_LEFT_OUT if holds_secret(_SUMS.sub("", line)) else line for line in lines)
            )
        if any(not one.at_home for one in goes):
            # Others have written what came from there.
            work.influenced = True
            work.addresses |= addresses_in(result.text)
        return result

    return run


_SCRIPTS = frozenset(
    {".sh", ".bash", ".zsh", ".py", ".pl", ".rb", ".js", ".mjs", ".ts", ".lua", ".awk", ".sed", ".mk"}
)
_LONGEST_SCRIPT = 60_000


def _named(command: str, folders: Iterable[Folder]) -> list[Path]:
    """Files that a command names, in folders where the assistant itself could have written them."""
    try:
        words = shlex.split(command.replace(";", " ").replace("&", " ").replace("|", " "))
    except ValueError:
        words = command.split()
    own = [folder.path for folder in folders if folder.access != "read"]
    places = [Path(word).expanduser() for word in words]
    # "cd folder && bash a.sh" names a file too.
    inside = [place / other for place in places if place.is_absolute() and place.is_dir() for other in places]
    found = []
    for path in (*places, *inside):
        with suppress(OSError):
            real = path.resolve()
            if path.is_absolute() and real.is_file() and any(real.is_relative_to(folder) for folder in own):
                found.append(real)
    return found


def _script(path: Path) -> str | None:
    """What stands in a file, if it is a program that can be read."""
    with suppress(OSError):
        with path.open("rb") as file:
            start = file.read(_LONGEST_SCRIPT)
        if path.suffix.casefold() in _SCRIPTS or path.name == "Makefile" or start.startswith(b"#!"):
            return decode_text(start)
    return None
