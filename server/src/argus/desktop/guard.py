"""Which programs the assistant may use, and how carefully. No model can change this. The user can, in one way only:
by giving full control, which opens terminals and the settings of the system as well.

What a program is told apart by comes from the program itself, so this protects from a model that goes astray, not
from a program that wants to deceive.
"""

import re
from collections.abc import Collection

from ..errors import AppError, ErrorCode
from ..schemas import Care
from ..search import simplify


def _names(words: str) -> re.Pattern[str]:
    """Programs call themselves "org.kde.konsole", "konsole" or "Konsole-1". A name counts from its beginning on."""
    return re.compile(rf"(?<![a-z0-9])(?:{'|'.join(words.split())})", re.I)


#: They hold passwords, or ask for them.
_HIDDEN = _names(
    r"keepass bitwarden 1password enpass kwallet seahorse gcr-prompter pinentry polkit lxpolkit kdesu gksu lxqt-sudo "
    r"ksshaskpass ssh-askpass askpass proton-?pass nordpass lastpass dashlane kleopatra authenticator kscreenlocker "
    r"xscreensaver i3lock light-locker"
)
#: In a terminal and in a launcher, whatever is typed is a command.
_WITH_COMMANDS = (
    r"konsole xterm uxterm urxvt rxvt gnome-terminal kgx ptyxis alacritty kitty(?![a-z]) wezterm foot(?![a-z]) "
    r"ghostty qterminal terminator tilix yakuake guake tilda(?![a-z]) xfce4-terminal lxterminal mate-terminal "
    r"deepin-terminal terminology cool-retro-term st-256color warp(?![a-z]) hyper(?![a-z]) tabby(?![a-z]) krunner "
    r"rofi dmenu albert(?![a-z]) ulauncher xfce4-appfinder "
)
_COMMANDS = _names(_WITH_COMMANDS)
#: The settings of the system are the user's, and what controls another computer reaches further than anybody can see
#: from here.
_LOOK = _names(
    _WITH_COMMANDS + r"plasmashell xfce4-panel gnome-shell systemsettings kcmshell gnome-control-center "
    r"xfce4-settings xfce4-session plasma-discover gnome-software synaptic gparted partitionmanager gnome-disks "
    r"anydesk teamviewer rustdesk remmina krdc vncviewer virt-manager virtualbox vmware qemu claude(?![a-z])"
)
#: Whoever has built this assistant asks the user there for permission, in a window or in a terminal. Nobody else may
#: answer that.
_ASKS_THE_USER = re.compile(r"(?<![a-z0-9])claude(?![a-z])", re.I)
#: What is done there can reach other people, or run a command.
_EACH = _names(
    r"firefox navigator chrome google-chrome chromium brave opera vivaldi msedge microsoft-edge librewolf waterfox "
    r"epiphany falkon konqueror qutebrowser zen(?![a-z]) torbrowser tor(?![a-z]) thunderbird evolution kmail geary "
    r"mailspring betterbird outlook telegram discord vesktop slack signal whatsapp zapzap skype teams zoom element "
    r"viber hexchat konversation pidgin dino(?![a-z]) gajim neochat jami(?![a-z]) linphone code(?![a-z]) codium "
    r"vscodium cursor(?![a-z]) jetbrains sublime zed(?![a-z]) eclipse netbeans android-studio qtcreator kdevelop "
    r"gnome-builder emacs gvim"
)
#: The same, by what programs say they are for.
_LOOK_KINDS = frozenset({"TerminalEmulator", "RemoteAccess", "PackageManager", "Settings", "DesktopSettings"})
_EACH_KINDS = frozenset(
    {
        *("WebBrowser", "Email", "InstantMessaging", "Chat", "IRCClient", "VideoConference", "Telephony"),
        *("ContactManagement", "P2P", "FileTransfer", "IDE", "Debugger", "Emulator"),
    }
)
#: The page of the assistant in a browser, whose title ends with this name, also in the title of the browser's tools.
_OWN_PAGE = re.compile(r"(?:^|· | [—–-] )Argus(?:$| [—–-] )")


def is_own_page(title: str) -> bool:
    return _OWN_PAGE.search(title) is not None


def care_for(app: str, title: str, kinds: Collection[str] = (), *, known: bool = True, full: bool = False) -> Care:
    """`kinds` are the categories of the program's entry in the menu. `known`: whether there is such an entry.
    `full`: the user has given full control."""
    if _HIDDEN.search(app) or is_own_page(title):
        return "hidden"
    if _LOOK.search(app) or _LOOK_KINDS & set(kinds):
        typed = _COMMANDS.search(app) is not None or "TerminalEmulator" in kinds
        if not full or _ASKS_THE_USER.search(f"{app} {title}" if typed else app):
            return "look"
        return "commands" if typed else "system"
    if _EACH.search(app) or _EACH_KINDS & set(kinds) or not app or not known:
        return "each"
    return "usual"


#: What cannot be taken back, reaches others, costs something, or gives somebody more rights: how such words begin.
_WEIGHTY = """
delet remov eras trash discard overwrit reset format uninstall install send publish share upload submit buy order
payment purchas checkout subscrib donat transfer login logout signin signup allow grant authoriz authoris accept agree
confirm empty shutdown restart reboot unlock
oʻchir yubor joʻnat sotib toʻla buyurtma tasdiq rozi ruxsat saqlama chiqish kirish roʻyxat oʻrnat tozala nashr
удал стере отправ послат опубликов купит заказ оплат перевод войти выйти подтверд приня соглас разреш установ сброс
очист подписат поделит
"""
#: The same for whole words, and for the only word on a button.
_WHOLE = "pay post sign"
_ALONE = "replace yes almashtirish ha заменить да"
_NOT_KEPT = re.compile(r"\b(?:don.?t|do not|without|ne|bez) (?:sav|sohran)")


#: How the names of fields begin in which Enter only looks for something, or opens a page.
_LOOKS_UP = "search address find filter url location qidir izla manzil filtr поиск иска найти адрес фильтр"


def _simple(words: str) -> list[str]:
    return [simplify(word) for word in words.split()]


_HEAVY = re.compile(rf"\b(?:{'|'.join(_simple(_WEIGHTY))}|(?:{'|'.join(_simple(_WHOLE))})\b)")
_LONELY = frozenset(_simple(_ALONE))


_SEARCHING = re.compile(rf"\b(?:{'|'.join(_simple(_LOOKS_UP))})")


def looks_up(name: str) -> bool:
    """Whether Enter in a field with this name sends nothing to anybody but a search."""
    return _SEARCHING.search(simplify(name)) is not None


#: What stands on buttons that put a setting into effect.
_APPLIES = re.compile(
    r"\b(?:"
    + "|".join(
        _simple(
            "ok apply save enable disable connect disconnect update upgrade add new edit "
            "qoʻlla saqla yoq oʻchir ula uz yangila qoʻsh примен сохран включ выключ подключ отключ обнов добав"
        )
    )
    + ")"
)
#: Parts of a window that change something as soon as they are clicked on.
_SWITCHES = frozenset({"check box", "switch", "choice", "slider", "number field", "toggle button"})


def changes_settings(role: str, name: str) -> bool:
    """Whether a part of the settings does more than lead to another page of them."""
    return role in _SWITCHES or not name.strip() or _APPLIES.search(simplify(name)) is not None or is_weighty(name)


def is_weighty(name: str) -> bool:
    """Whether a button says that it does something which the user should decide about each time."""
    text = simplify(name).strip(" .…!?")
    return text in _LONELY or _HEAVY.search(text) is not None or _NOT_KEPT.search(text) is not None


# The keyboard

_KEYS = {
    "enter": "Return",
    "return": "Return",
    "esc": "Escape",
    "escape": "Escape",
    "tab": "Tab",
    "space": "space",
    "backspace": "BackSpace",
    "delete": "Delete",
    "del": "Delete",
    "insert": "Insert",
    "home": "Home",
    "end": "End",
    "pageup": "Prior",
    "page_up": "Prior",
    "pagedown": "Next",
    "page_down": "Next",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "menu": "Menu",
    "+": "plus",
    "plus": "plus",
    "-": "minus",
    "minus": "minus",
    "=": "equal",
    ",": "comma",
    ".": "period",
    "/": "slash",
    ";": "semicolon",
    "'": "apostrophe",
    "[": "bracketleft",
    "]": "bracketright",
    "\\": "backslash",
    "`": "grave",
    "*": "asterisk",
    "(": "parenleft",
    ")": "parenright",
    "%": "percent",
} | {f"f{number}": f"F{number}" for number in range(1, 13)}
_HOLD = {
    "ctrl": "Control_L",
    "control": "Control_L",
    "shift": "Shift_L",
    "alt": "Alt_L",
    "super": "Super_L",
    "meta": "Super_L",
    "win": "Super_L",
    "cmd": "Super_L",
}
#: These do not belong to a program, but to the desktop: they open a launcher or a terminal, or end the session.
_OF_DESKTOP = [(["alt"], key) for key in ("f1", "f2", "f3", "space", "tab")]
#: These end the session, lock it, or leave the desktop.
_ENDS = frozenset({"delete", "backspace", "l", "q", *(f"f{number}" for number in range(1, 13))})
#: These delete, send or leave something, in most programs.
_WEIGHTY_KEYS = frozenset({"delete", "shift+delete", "ctrl+enter", "ctrl+delete", "ctrl+q", "alt+f4", "ctrl+shift+w"})
#: These only move about, or write a digit or a sign. Nothing is sent, deleted or confirmed by them.
_HARMLESS_KEYS = frozenset(
    {
        *("up", "down", "left", "right", "home", "end", "pageup", "page_up", "pagedown", "page_down", "tab"),
        *("shift+tab", *"0123456789+-*/=(),.%"),
    }
)
_SUM = re.compile(r"[\d .,+\-*/×÷=()%^−]+")


def is_harmless(whole: str) -> bool:
    return whole in _HARMLESS_KEYS


def is_sum(text: str) -> bool:
    """Only numbers and signs, as for a calculator. It has no key that could confirm something."""
    return _SUM.fullmatch(text) is not None


def keys(text: str, *, full: bool = False) -> tuple[list[str], str, str, bool]:
    """A shortcut like "ctrl+shift+s": what is held, the key itself, both the way people write it, and whether it is
    one that needs the user's word each time. With `full` control, those of the desktop can be pressed as well."""
    words = [word.strip().casefold() for word in re.split(r"\+(?=.)", text.strip().removeprefix("+"))]
    if text.strip() == "+":
        words = ["+"]
    *held, key = words
    if full and not held and _HOLD.get(key) == "Super_L":
        return [], "Super_L", "super", False
    if not key or any(word not in _HOLD for word in held):
        raise _not_understood(text)
    sign = _KEYS.get(key) or (key if len(key) == 1 and key.isascii() and key.isalnum() else None)
    if sign is None:
        raise _not_understood(text)
    names = [_HOLD[word] for word in dict.fromkeys(held)]
    plain = [name.removesuffix("_L").replace("Control", "ctrl").casefold() for name in names]
    of_desktop = "super" in plain or {"ctrl", "alt"} <= set(plain)
    key = {"return": "enter", "del": "delete", "escape": "esc"}.get(key, key)
    if (of_desktop and key in _ENDS) or (not full and (of_desktop or (plain, key) in _OF_DESKTOP)):
        raise AppError(
            403,
            ErrorCode.PROTECTED,
            f"{text} would end or lock the session. That is up to the user."
            if full
            else f"{text} belongs to the desktop and not to a program, so it cannot be pressed. Use open_app and "
            "use_window instead.",
        )
    whole = "+".join([*sorted(plain, key=("super", "ctrl", "shift", "alt").index), key])
    return names, sign, whole, whole in _WEIGHTY_KEYS


def _not_understood(text: str) -> AppError:
    return AppError(
        422,
        ErrorCode.BAD_ARGUMENTS,
        f"{text!r} is no shortcut. Write one key, or one with ctrl, shift and alt before it, like ctrl+s, f5, enter "
        "or shift+tab. Use type_text for text.",
    )


def hands_off(name: str, care: Care) -> AppError:
    why = "what it holds is private" if care == "hidden" else "you may look at it, but not use it"
    return AppError(403, ErrorCode.PROTECTED, f"{name} is off limits: {why}. The user has to do this themselves.")
