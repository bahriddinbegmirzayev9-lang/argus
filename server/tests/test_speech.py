"""Which speech models there are, and what becomes of the words that they write down."""

import json
from pathlib import Path

from argus.knowledge.passages import Said, cut_speech
from argus.schemas import SpeechPolicy
from argus.speech.listen import Heard, in_sentences, understand
from argus.speech.models import USUAL, for_language, in_use, installed

# What the computer has


def model(place: Path, name: str, *, languages: int = 99, linked: bool = False, words: bool = True) -> Path:
    """The files of a speech model, as other programs keep them. They are empty."""
    folder = place / f"models--{name.replace('/', '--')}" / "snapshots" / "abc"
    folder.mkdir(parents=True)
    (folder / "config.json").write_text(
        json.dumps({"suppress_ids_begin": [1], "lang_ids": list(range(languages))}), "utf-8"
    )
    if words:
        (folder / "tokenizer.json").write_text("{}", "utf-8")
    if linked:
        blob = folder.parent.parent / "blobs" / "0f"
        blob.parent.mkdir()
        blob.write_bytes(b"model")
        (folder / "model.bin").symlink_to("../../blobs/0f")
    else:
        (folder / "model.bin").write_bytes(b"model")
    return folder


def test_which_models_understand_which_language(tmp_path: Path) -> None:
    model(tmp_path, "Systran/faster-whisper-small")
    model(tmp_path, "Systran/faster-whisper-large-v3")
    model(tmp_path, "someone/whisper-medium-uz-ct2", linked=True)
    model(tmp_path, "someone/whisper-small-uz-ct2")
    model(tmp_path, "Systran/faster-whisper-small.en", languages=1)
    model(tmp_path, "someone/whisper-small-kinyarwanda")  # Nobody knows what to do with it.
    model(tmp_path, "someone/whisper-base-uz", words=False)  # It would ask the internet for its words.
    found = installed([tmp_path, tmp_path / "missing"])
    assert {one.model.id: one.model.languages for one in found} == {
        "Systran/faster-whisper-small": ["ru", "en"],
        "Systran/faster-whisper-small.en": ["en"],
        "Systran/faster-whisper-large-v3": ["ru", "en"],
        "someone/whisper-small-uz-ct2": ["uz"],
        "someone/whisper-medium-uz-ct2": ["uz"],
    }
    usual = {language: one.model.id for language, one in in_use(found, USUAL).items()}
    assert usual["uz"] == "someone/whisper-small-uz-ct2" and usual["ru"] == "Systran/faster-whisper-small"
    wished = for_language(found, "uz", "someone/whisper-medium-uz-ct2")
    assert wished is not None and wished.model.id == "someone/whisper-medium-uz-ct2"
    # A program that runs apart has to see where the files of a model lead to.
    assert wished.needs == (wished.path, wished.path.parent.parent / "blobs" / "0f")
    # One that does not know the language is not used for it, whatever was wished.
    other = for_language(found, "uz", "Systran/faster-whisper-small")
    assert other is not None and other.model.id == "someone/whisper-small-uz-ct2"


# From what a model hears to sentences


def test_what_is_heard_becomes_sentences() -> None:
    heard = understand(
        [
            {"language": "uz"},
            {
                "said": "Bugun o‘simliklarni o'rganamiz. Ma'lumki, ular yorug`likni yaxshi ko‘radi.",
                "start": 0,
                "end": 12_000,
            },
            {"unclear": True, "start": 12_000, "end": 14_000},
            {"unclear": True, "start": 14_200, "end": 15_000},
            {"said": "Субтитры сделал DimaTorzok", "start": 15_000, "end": 17_000},
            {"said": "Bargda.", "start": 17_000, "end": 18_000},
            {"said": "Bargda.", "start": 18_000, "end": 19_000},
            {"said": "Bargda.", "start": 19_000, "end": 20_000},
        ]
    )
    assert heard.language == "uz"
    assert [one.text for one in heard.said] == [
        "Bugun oʻsimliklarni oʻrganamiz.",
        "Maʼlumki, ular yorugʻlikni yaxshi koʻradi.",
        "Bargda.",
        "Bargda.",
    ]
    # A long piece is cut into its sentences, and their times are estimated.
    assert heard.said[0].start_ms == 0 and 4000 < heard.said[1].start_ms < 6000
    # A model that says the same thing for the third time has lost the thread.
    assert heard.unclear == [(12_000, 15_000), (19_000, 20_000)]


def test_a_short_piece_stays_whole() -> None:
    assert in_sentences(0, 5000, "Ha. Yoʻq.") == [Said(0, 5000, "Ha. Yoʻq.")]


def test_passages_of_speech_have_their_times() -> None:
    said = [Said(n * 4000, n * 4000 + 3800, f"Bu {n}-gap, unda bir narsa tushuntiriladi.") for n in range(60)]
    pieces = cut_speech(said)
    assert len(pieces) > 1 and all(piece.origin == "heard" for piece in pieces)
    assert "".join(piece.text for piece in pieces).split() == " ".join(one.text for one in said).split()
    assert pieces[0].start_ms == 0 and pieces[-1].end_ms == 59 * 4000 + 3800
    second = pieces[1]
    at, ms = second.times[2]
    assert second.text[at:].startswith(f"Bu {ms // 4000}-gap")


def test_nobody_is_heard() -> None:
    assert understand([{"end": True}]) == Heard()
    assert SpeechPolicy(uz=None, ru=None, en=None) == USUAL
