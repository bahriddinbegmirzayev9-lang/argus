"""Tells kinds of files apart by their content, never by their name."""

from typing import Literal

type FileKind = Literal["pdf", "picture", "archive", "media", "text", "unknown"]

#: How much of a file `recognise` needs.
HEAD = 4096

_PICTURES = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"BM", b"II*\x00", b"MM\x00*")
_ARCHIVES = (b"PK\x03\x04", b"\x1f\x8b\x08")
_MEDIA = (
    b"ID3",
    b"OggS",
    b"fLaC",
    b"\x1a\x45\xdf\xa3",  # Matroska and WebM
    b"FLV\x01",
    b"#!AMR",
    b"\x30\x26\xb2\x75\x8e\x66\xcf\x11",  # Windows Media
    b"\x00\x00\x01\xba",  # MPEG
    b"\x00\x00\x01\xb3",
    b".RMF",
    b"FORM",  # AIFF
    b"caff",
)


#: Matroska and WebM, Flash video, MPEG.
_FILMS = (b"\x1aE\xdf\xa3", b"FLV", b"\x00\x00\x01\xba", b"\x00\x00\x01\xb3")


def recognise(head: bytes) -> FileKind:
    if b"%PDF-" in head[:1024]:
        return "pdf"
    if head[:4] == b"RIFF":
        return "picture" if head[8:12] == b"WEBP" else "media"
    if head.startswith(_PICTURES):
        return "picture"
    if head[4:8] == b"ftyp":
        return "picture" if head[8:12] in (b"avif", b"avis", b"heic", b"heix", b"mif1") else "media"
    if head.startswith(_ARCHIVES) or head[257:262] == b"ustar":
        return "archive"
    if head.startswith(_MEDIA) or _is_audio_stream(head) or _is_transport_stream(head):
        return "media"
    # Text has no zeros in it, apart from UTF-16, which begins with a mark.
    return "unknown" if b"\x00" in head and not head.startswith((b"\xff\xfe", b"\xfe\xff")) else "text"


def is_film(head: bytes) -> bool:
    """Whether a recording of this kind usually has something to see. Only reading it can tell for certain."""
    if head[4:8] == b"ftyp":
        return head[8:11] not in (b"M4A", b"M4B")
    return head.startswith(_FILMS) or (head[:4] == b"RIFF" and head[8:12] == b"AVI ") or _is_transport_stream(head)


def _is_audio_stream(head: bytes) -> bool:
    """MP3 and AAC without a header: they begin with a frame, and the bits of a frame cannot be just any."""
    if len(head) < 4 or head[0] != 0xFF or head[1] & 0xE0 != 0xE0 or head[:2] in (b"\xff\xfe", b"\xff\xff"):
        return False
    if head[1] & 0xF6 == 0xF0:  # AAC
        return head[2] >> 2 & 0xF < 13
    layer, rate, frequency = head[1] >> 1 & 3, head[2] >> 4, head[2] >> 2 & 3
    return layer != 0 and rate not in (0, 15) and frequency != 3


def _is_transport_stream(head: bytes) -> bool:
    return len(head) > 376 and head[0] == head[188] == head[376] == 0x47
