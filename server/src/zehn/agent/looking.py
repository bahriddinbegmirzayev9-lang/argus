"""Which commands only look at the network, at the system or at other programs.

Whatever only reads files needs no such list: it runs in a place that is closed (`sandbox.Reach`). But some commands
are of use only if they see the real network, the services of the system or the other programs. They run without a
question if every part of them is known here and stands there to the letter: no variables, nothing that is put in from
other commands, no program that could do more.
"""

import ipaddress
import re
from dataclasses import dataclass

_PIECE = re.compile(
    r"""(?P<space>[ \t]+)
    | (?P<join> \|\|? | && | ; | \n )
    | (?P<quiet> (?:[12&]>|2>>|>|<)[ ]?/dev/null(?![\w/.-]) | 2>&1 )
    | (?P<note> \#[^\n]* )
    | (?P<word> (?: [\w@%+=:,./^~-] | '[^'\n]*' | "[^"$`\\\n]*" )+ )""",
    re.X,
)
_QUOTED = re.compile(r"""'([^']*)'|"([^"]*)\"""")
#: In these places other things stand than files: other programs with all that they know, cameras, and doors to both.
_NOT_READ = re.compile(
    r"/proc/(?!(?:cpuinfo|meminfo|loadavg|uptime|version|mounts|partitions|swaps|stat|net/\w+)$)|/dev/(?!null$)|/run/"
)

#: Where a command begins: at the start, after what joins commands, and after programs that run others.
_BEGINS = (
    r"(?:^|[;&|(`\n]|\$\(|\b(?:env|nohup|time|exec|xargs|setsid|command|nice|timeout \S+|then|do|else|-exec|"
    r"(?:sudo|doas|pkexec)(?:\s+-\S+)*)\s|"
    r"\b(?:ba|z|da)?sh\s+-\w*c\s*)[\s\"']*(?:\w+=\S*\s+)*(?:/[\w./-]*/)?"
)


def begins_with(words: str) -> re.Pattern[str]:
    """Finds these where a command begins, and not where they are only something that is looked for."""
    return re.compile(rf"{_BEGINS}(?:{'|'.join(words.split())})(?![\w-])")


_LANGUAGE = re.compile(r"(?:LANG|LC_ALL|LANGUAGE)=[\w.-]*")
_PLACES = re.compile(r"(?:/usr(?:/local)?)?/s?bin/([\w.-]+)")

#: Whatever stands after them, they change nothing: either they cannot, or it takes the administrator.
_FREE = frozenset(
    """
    ip iw iwconfig iwlist ifconfig route arp ss netstat nstat lsof pgrep pidof pstree top w who vmstat iostat mpstat
    nvidia-smi free uptime df du lsblk lscpu lspci lsusb lsmod sensors uname nproc arch hostname whoami id groups date
    cal locale cat head tail wc nl tac uniq cut tr column paste ls stat file which whereis basename dirname realpath
    readlink md5sum sha1sum sha256sum strings echo printf true false sleep jq dmesg iwgetid findmnt lsb_release last
    acpi diff cmp comm od xxd hexdump fold seq rev zcat
    """.split()  # noqa: SIM905 - easier to read than a hundred strings
)
#: What may stand after others, written as one line.
_AFTER = {
    "awk": r"(?:-F ?\S{1,3} )?(?:-v \w+=[\w.:-]* )*(?!.*(?:system|getline|close|ARG[VC]|ENVIRON|[|>@]|/inet))[^-].*",
    "sed": r"(?:-[nEr]+ )*(?:(?:(?:\d+|\$)(?:,(?:\d+|\$))?[pdq]"
    r"|s([/|#,:])(?:(?!\1).)*\1(?:(?!\1).)*\1[gIip\d]*)(?:; ?|$))+",
    # Not through folders: some hold what other programs know.
    "grep": r"(?!(?:.* )?(?:-[a-zA-Z]*[rRdD]|--(?:rec|deref|dir|dev))).*",
    "sort": r"(?!.*--(?:comp|files0)).*",
    "systemctl": r"(?:--(?:no-pager|failed|all|type=\w+|state=\w+|property=\w+) |-[apn] ?\w* )*"
    r"(?:(?:status|is-[a-z-]+|list-[a-z-]+|show|cat|--failed|--version)(?: (?!--user)\S+)*)?",
    "journalctl": r"(?!.*--(?:vac|rot|fl|sy|rel|sm|up|set|user|root|dir|file|m)).*",
    "loginctl": r"(?:list-[a-z-]+|(?:session|user|seat)-status|show-[a-z]+)?(?: \S+)*",
    **dict.fromkeys(("hostnamectl", "timedatectl", "localectl"), r"(?:status|show|list-[a-z0-9-]+)?"),
    "resolvectl": r"(?:status|statistics|dns|domain)?(?: \w+)?",
    "bluetoothctl": r"(?:devices(?: \w+)?|list|show|info [0-9A-F:]{17})",
    "upower": r"(?:-[ed]|--dump|--enumerate|-i \S+)",
    "rfkill": r"(?:list(?: \w+)?)?",
    "mount": r"(?:-l)?(?: ?-t \w+)?",
    "swapon": r"-s|--summary|--show(?:=[\w,]+)?",
    "lshw": r"(?:-(?:short|businfo|quiet|sanitize|numeric|json)(?: |$)|-(?:class|c|C) \w+(?: |$))*",
    "v4l2-ctl": r"(?:(?:-d|--device) \S+ )?--(?:list-devices|list-formats|list-formats-ext|list-ctrls|all|info)",
    "command": r"-[vV](?: [\w.+-]+)+",
    "type": r"(?:-[at]+ )?[\w.+-]+(?: [\w.+-]+)*",
    # What is installed. Their other options could make them run something.
    "apt": r"(?:list|show|search|policy|depends|rdepends)"
    r"(?: (?:--(?:installed|upgradable|upgradeable|all-versions|names-only|full)|-[anfq]+"
    r"|[\w.+:*/~^$][\w.+:*/~^$-]*))*",
    "apt-cache": r"(?:show|search|policy|depends|rdepends|showpkg|madison|stats)"
    r"(?: (?:--(?:names-only|full|installed)|-[anfq]+|[\w.+:*^$][\w.+:*^$-]*))*",
    "dpkg": r"(?:-[lsLSp]|--(?:list|status|listfiles|search|get-selections|print-architecture))(?: [\w./+:*][^ ]*)*",
    "dpkg-query": r"(?:-[lsLSW]|--(?:list|status|listfiles|search|show))"
    r"(?: (?:-f ?\S+|--showformat=\S+|[\w./+:*][^ ]*))*",
    "snap": r"(?:list|info|find|version)(?: [\w.+][\w.+-]*)*",
    "flatpak": r"(?:list|info|search|remotes)(?: (?:--(?:app|runtime|user|system)|--columns=[\w,]+|[\w.+][\w.+-]*))*",
    **dict.fromkeys(("pip", "pip3"), r"(?:list|show|freeze)(?: [\w.+][\w.+-]*)*"),
    "docker": r"(?:ps|images|info|version|(?:container|image|volume|network) ls)"
    r"(?: (?:-[aq]+|--(?:all|quiet|no-trunc)))*",
    # It takes shortened words, so only those that look are known.
    "nmcli": r"(?:(?:-[tpaco]|--(?:terse|pretty|overview)"
    r"|(?:-[fgmce]|--(?:fields|get-values|mode|colors|escape)) [\w.,:-]+) )*"
    r"(?:g(?:eneral)?(?: status| permissions| logging| hostname)?|r(?:adio)?(?: all| wifi| wwan)?"
    r"|n(?:etworking)?(?: connectivity(?: check)?)?"
    r"|c(?:on|onnection)?(?: show(?: --active)?(?: (?!-)[^\n]+)?)?"
    r"|d(?:ev|evice)?(?: (?:status|show(?: \w+)?|wifi(?: list(?: (?:ifname \w+|--rescan \w+))*)?))?)?",
}
#: Whatever program it is, then it only says something about itself.
_ABOUT = ("--version", "--help")
#: But with these it had better not be tried.
_ENDING = frozenset(("shutdown", "reboot", "poweroff", "halt", "init", "telinit", "killall5", "xkill"))
_AFTER["gawk"] = _AFTER["mawk"] = _AFTER["awk"]
_AFTER["egrep"] = _AFTER["fgrep"] = _AFTER["grep"]
_KNOWN = {name: re.compile(rf"(?:{after}) ?", re.S) for name, after in _AFTER.items()}
#: Every word after "ps". A bare "e" would show what other programs were given, and passwords are often among that.
_OF_PS = re.compile(r"(?!.*env)(?:-\S+|[auxwfjlhoT]+|\d+|[a-z%_]+(?:=\w*)?(?:,[a-z%_]+(?:=\w*)?)+)")


@dataclass(frozen=True, slots=True)
class _Form:
    """What may stand after a program that goes somewhere. All other words are where it goes."""

    alone: re.Pattern[str]
    #: These take the next word along.
    valued: re.Pattern[str] = re.compile(r"(?!)")
    first: tuple[str, ...] = ()


def _form(alone: str, valued: str = "(?!)", first: tuple[str, ...] = ()) -> _Form:
    return _Form(re.compile(alone), re.compile(valued), first)


_ASKS = r"\+\w+(?:=\w+)?|-[46]|(?i:a|aaaa|mx|ns|txt|soa|cname|ptr|srv|caa|ds|dnskey)|-(?:type|query)=\w+"
_GOING = {
    **dict.fromkeys(("ping", "ping6"), _form(r"-[46nqDOv]+|-[ciwW][\d.]+", r"-[ciwWst]")),
    "tracepath": _form(r"-[46nb]+", r"-[mlp]"),
    "traceroute": _form(r"-[46n]+", r"-[mqwfN]"),
    "mtr": _form(r"-[rnbwz46]+|--(?:report|report-wide|no-dns)", r"-[ci]|--report-cycles"),
    "dig": _form(_ASKS, r"-[xt]"),
    "host": _form(r"-[av46]+", r"-t"),
    "nslookup": _form(_ASKS),
    "whois": _form(r"-H"),
    "curl": _form(
        r"-[sSLIikvfg46]+|--(?:silent|show-error|location|head|include|insecure|verbose|fail|compressed|ipv[46])",
        r"-[sSLIikvfg46]*[mow]|--(?:max-time|connect-timeout|output|write-out|retry|max-redirs)",
    ),
    "wget": _form(r"-[qSnvc]+|-nv|-qO-|-O-|--(?:spider|quiet|no-verbose|server-response)", r"-q?[OTt]"),
    "git": _form(
        r"--(?:depth=\d+|single-branch|heads|tags|quiet)|-q", r"--depth|--branch|-b", ("clone", "ls-remote")
    ),
    # Without what tries out weak places: that is more than looking.
    "nmap": _form(
        r"-s[TSVnLP]|-Pn|-T[0-4]|-[nRF46]|-v+|--(?:open|reason|version-light)|--top-ports=\d+"
        r"|-p(?:-|[\d,TU:-]+)|-oG-?",
        r"-p|-o[NGX]|--(?:top-ports|max-retries|host-timeout|max-rate)",
    ),
}
#: These see nothing, or something else, in a closed place. A command with them that is not known here is asked about.
_REAL_PROGRAMS = begins_with(
    "ip iw iwconfig iwlist ifconfig route arp ss netstat nstat lsof ps pgrep pidof pstree top htop btop w who fuser "
    "nvidia-smi systemctl loginctl hostnamectl timedatectl localectl resolvectl bluetoothctl upower rfkill nmcli "
    "ping ping6 tracepath traceroute mtr dig host nslookup drill whois curl wget aria2c http https lynx w3m links "
    "nmap zmap rustscan yt-dlp speedtest speedtest-cli avahi-browse wpctl pactl pw-cli amixer arecord playerctl "
    "brightnessctl v4l2-ctl docker podman kubectl virsh psql mysql redis-cli mongosh openssl getent apt apt-get "
    "snap flatpak pip pip3 npm npx yarn pnpm cargo uv uvx wl-paste xclip xsel xprop xrandr xdpyinfo xwininfo xinput "
    "iwgetid findmnt mount swapon last acpi lshw"
)
_REAL = re.compile(
    r"\bgit\s+(?:\S+\s+)*?(?:clone|fetch|pull|ls-remote|submodule)\b|/proc/[\d$*\[]|/dev/(?:video|snd|input|sd|nvme)"
    r"|/run/user|\$\{?(?:XDG_|DISPLAY|DBUS)"
)
_HIDDEN = re.compile(r"(?:~|\$\{?HOME\}?|/home/[\w.-]+)[\"']?/\.\w")

#: These change something that everybody hears or sees at once, and can change back.
_LIGHT = re.compile(
    r"wpctl set-(?:volume|mute)(?: -l [\d.]+)? @DEFAULT_AUDIO_(?:SINK|SOURCE)@ [\d.]+%?[+-]?|"
    r"wpctl set-mute @DEFAULT_AUDIO_(?:SINK|SOURCE)@ toggle|"
    r"pactl set-(?:sink|source)-(?:volume|mute) @DEFAULT_(?:SINK|SOURCE)@ (?:[+-]?\d+%|[01]|toggle)|"
    r"amixer(?: -q)?(?: -D pulse)? s(?:et|set) '?Master'? (?:\d+%[+-]?|mute|unmute|toggle)|"
    r"playerctl(?: -a)? (?:play|pause|play-pause|stop|next|previous)|"
    r"brightnessctl(?: -q)? s(?:et)? [+-]?\d+%[+-]?"
)


_TARGET = re.compile(
    r"@?(?:(?P<way>https?|git)://)?(?P<host>localhost|_gateway|(?:[\w-]+\.)+[a-z]{2,}"
    r"|(?:\d{1,3}\.){3}\d{1,3}(?P<many>-\d{1,3}|/\d{1,2})?|\[?[\da-f]*:[\da-f:]*:[\da-f]*(?:%\w+)?\]?)"
    r"(?P<port>:\d+)?(?P<rest>[/?#]\S*)?",
    re.I,
)


@dataclass(frozen=True, slots=True)
class Target:
    """Where a command goes."""

    whole: str
    host: str
    #: Whether there is nothing after the name that could carry something along.
    plain: bool
    scanned: bool

    @property
    def at_home(self) -> bool:
        """In the user's own network, or this computer itself."""
        if self.host in ("localhost", "_gateway"):
            return True
        try:
            place = ipaddress.ip_network(re.sub(r"-\d+$|%\w+$", "", self.host), strict=False)
        except ValueError:
            return False
        return place.is_private or place.is_loopback or place.is_link_local

    @property
    def telling(self) -> bool:
        """Whether going there could tell somebody more than that this computer is there."""
        if self.at_home:
            return not self.plain and "?" in self.whole
        names = self.host.removeprefix("www.").split(".")
        return not self.plain or (len(names) > 2 and not self.host.replace(".", "").isdigit()) or len(self.host) > 40


_NUMBERS = re.compile(r"(?:\d{1,3}\.){3}\d{1,3}\b")


def _target(word: str, found: re.Match[str], *, scanned: bool) -> Target:
    whole = word.removeprefix("@") if found["way"] else f"http://{word.removeprefix('@')}"
    host = found["host"].strip("[]").casefold()
    return Target(whole, host, not (found["rest"] or "").strip("/"), scanned)


def _words(command: str) -> list[list[str]] | None:
    """The commands of a line, or null if it does not stand there to the letter what they do."""
    found: list[list[str]] = [[]]
    at, before = 0, ""
    while at < len(command):
        piece = _PIECE.match(command, at)
        kind = (piece and piece.lastgroup) or ""
        if piece is None or (before == "word" and kind == "note"):
            return None
        if kind == "word":
            found[-1].append(_QUOTED.sub(lambda quoted: quoted[1] or quoted[2] or "", piece[0]))
        elif kind == "join":
            found.append([])
        at, before = piece.end(), kind
    return [words for words in found if words]


def _goes_to(name: str, words: list[str]) -> list[Target] | None:
    """Where a program goes, or null if something after it is not known here."""
    form, found, skip = _GOING[name], [], False
    if form.first:
        if not words or words[0] not in form.first:
            return None
        words = words[1:]
    for word in words:
        if skip:
            skip = False
        elif form.alone.fullmatch(word):
            pass
        elif form.valued.fullmatch(word):
            skip = True
        elif target := _TARGET.fullmatch(word):
            found.append(_target(word, target, scanned=name == "nmap"))
        elif not (name == "git" and found and re.fullmatch(r"[\w.-]+", word)):
            return None
    return found or None


def targets(command: str) -> list[Target] | None:
    """Where a command goes that only looks at something, or null if it is not known to be one."""
    commands = _words(command)
    if not commands:
        return None
    found: list[Target] = []
    for words in commands:
        while words and _LANGUAGE.fullmatch(words[0]):
            words = words[1:]
        if not words or any(_NOT_READ.search(word) for word in words):
            return None
        name, after = words[0], words[1:]
        if place := _PLACES.fullmatch(name):
            name = place[1]
        if len(after) == 1 and after[0] in _ABOUT and name not in _ENDING and re.fullmatch(r"[\w.+-]+", name):
            continue
        if name in _GOING:
            if (goes := _goes_to(name, after)) is None:
                return None
            found += goes
        elif name == "ps":
            if not all(_OF_PS.fullmatch(word) for word in after):
                return None
        elif name not in _FREE and not (name in _KNOWN and _KNOWN[name].fullmatch(" ".join(after))):
            return None
    return found


def goes_elsewhere(command: str) -> list[Target]:
    """The addresses that stand in a command which is not known here, as far as they can be told from its words."""
    found = []
    for word in re.split(r"[\s'\"`;|&<>()=,]+", command):
        if ("://" in word or _NUMBERS.match(word)) and (target := _TARGET.fullmatch(word)):
            found.append(_target(word, target, scanned=False))
    return [one for one in found if not one.at_home]


def needs_more(command: str) -> bool:
    """Whether a command would see nothing, or something wrong, in a closed place."""
    return _REAL_PROGRAMS.search(command) is not None or _REAL.search(command) is not None


def names_hidden(command: str) -> bool:
    """Whether it is about something hidden in the home folder. Nobody sees that without being asked for it."""
    return _HIDDEN.search(command) is not None


def is_light(command: str) -> bool:
    """Whether it only makes something louder, brighter or quiet."""
    return _LIGHT.fullmatch(" ".join(command.split())) is not None
