"""The simple voices, and the program behind them."""

import io
import shutil
import struct
import wave

from .. import sandbox
from ..errors import AppError, ErrorCode
from ..schemas import OwnLanguage, VoiceInfo

ESPEAK = shutil.which("espeak-ng")
#: Words in a minute at the usual speed.
_PACE = 155
_MOST_SOUND = 64 * 1024 * 1024
#: What espeak-ng calls the languages, and how a woman's voice is made from them.
_NAMES: dict[OwnLanguage, str] = {"uz": "uz", "ru": "ru", "en": "en-us"}
_WOMAN = "+f3"


def _simple(language: OwnLanguage, *, woman: bool) -> VoiceInfo:
    return VoiceInfo(
        id=f"simple/{_NAMES[language]}{_WOMAN if woman else ''}",
        language=language,
        name=None,
        sounds="woman" if woman else "man",
        natural=False,
        installed=True,
        size=None,
        source=None,
        license=None,
        installation=None,
    )


SIMPLE = tuple(_simple(language, woman=woman) for language in _NAMES for woman in (False, True))


async def simple(voice: str, text: str, speed: float) -> bytes:
    """The sound of a text as a WAV file."""
    command = [ESPEAK or "espeak-ng", "--stdin", "--stdout", "-b", "1", "-v", voice.removeprefix("simple/")]
    command += ["-s", str(round(_PACE * speed))]
    ended = await sandbox.run(sandbox.apart(command), patience=30, stdin=text.encode(), most=_MOST_SOUND)
    if ended.code != 0:
        raise AppError(500, ErrorCode.INTERNAL, f"espeak-ng ended with {ended.code}")
    return _whole(ended.output)


def wave_of(samples: bytes, rate: int) -> bytes:
    """A WAV file with one channel of 16-bit samples."""
    made = io.BytesIO()
    with wave.open(made, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(samples[: len(samples) // 2 * 2])
    return made.getvalue()


def _whole(sound: bytes) -> bytes:
    """While it writes, the program does not know yet how long the sound will be, so its first lines are wrong."""
    if sound[:4] != b"RIFF" or sound[36:40] != b"data":
        raise AppError(500, ErrorCode.INTERNAL, "espeak-ng gave no sound")
    (rate,) = struct.unpack("<I", sound[24:28])
    return wave_of(sound[44:], rate)
