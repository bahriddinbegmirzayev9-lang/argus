"""What an address leads to, as far as it says so itself."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlencode

import httpx

from ..errors import AppError, ErrorCode
from ..schemas import SourceKind

_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)
#: Added to links by those who want to know who follows them. The page is the same without.
TRACKING = re.compile(r"^(?:utm_\w+|fbclid|gclid|yclid|dclid|msclkid|igshid|mc_[ce]id|_openstat|ref_src|si)$", re.I)
_YOUTUBE = ("youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "youtube-nocookie.com")
_VIDEO_ID = re.compile(r"^[\w-]{11}$")
_NAME = re.compile(r"^[\w.-]+$")
#: Parts of GitHub that look like somebody's name.
_NOT_OWNERS = re.compile(
    r"^(?:about|apps|collections|customer-stories|enterprise|explore|features|issues|login|marketplace|notifications|"
    r"orgs|pricing|pulls|search|security|settings|sponsors|team|topics|trending)$",
    re.I,
)


@dataclass(frozen=True, slots=True)
class Link:
    kind: SourceKind
    #: In its usual form, so that the same place is recognised however it was written.
    address: str
    #: What to call it until more is known.
    name: str
    #: In a repository: the parts after its name. They can be a branch, a folder, or both.
    within: tuple[str, ...] = ()
    #: Where to fetch it, if that is somewhere else.
    source: str | None = None


def understand(text: str) -> Link:
    """Raises `AppError` if it is no address of the web."""
    url = parse(text)
    host = url.host.removeprefix("www.")
    if host in _YOUTUBE and (video := _video(url, host)):
        return video
    if host == "github.com" and (found := _github(url)):
        return found
    # What is left of the address keeps its order and its writing, because some sites care.
    given = parse_qsl(url.query.decode(), keep_blank_values=True)
    if any(TRACKING.match(name) for name, _ in given):
        query = urlencode([(name, value) for name, value in given if not TRACKING.match(name)])
        url = url.copy_with(query=query.encode() or None)
    address = str(url)
    path = unquote(url.path).rstrip("/")
    return Link("page", address, f"{host}{path}"[:160])


def parse(text: str) -> httpx.URL:
    """An address of the web without its fragment. It may lack "https://" at the beginning."""
    text = text.strip()
    if not _SCHEME.match(text) or re.match(r"^[\w.-]+:\d+(?:/|$)", text):
        text = f"https://{text}"
    try:
        url = httpx.URL(text).copy_with(fragment=None)
    except (httpx.InvalidURL, ValueError, UnicodeError):
        raise AppError(422, ErrorCode.ADDRESS_INVALID) from None
    is_name = "." in url.host.strip(".") or ":" in url.host
    if url.scheme not in ("http", "https") or not is_name or re.search(r"[\s<>\"]", url.host):
        raise AppError(422, ErrorCode.ADDRESS_INVALID)
    if url.userinfo:
        # A name and a password in an address would be kept, and shown.
        raise AppError(422, ErrorCode.ADDRESS_INVALID, "it contains a name or a password")
    return url if url.path else url.copy_with(path="/")


def _video(url: httpx.URL, host: str) -> Link | None:
    parts = [part for part in url.path.split("/") if part]
    video_id = ""
    if host == "youtu.be":
        video_id = parts[0] if parts else ""
    elif parts[:1] == ["watch"]:
        video_id = url.params.get("v", "")
    elif len(parts) > 1 and parts[0] in ("shorts", "live", "embed", "v"):
        video_id = parts[1]
    if not _VIDEO_ID.match(video_id):
        return None
    return Link("video", f"https://www.youtube.com/watch?v={video_id}", f"YouTube {video_id}")


def _github(url: httpx.URL) -> Link | None:
    parts = [unquote(part) for part in url.path.split("/") if part]
    if len(parts) < 2 or _NOT_OWNERS.match(parts[0]):
        return None
    owner, name = parts[0], parts[1].removesuffix(".git")
    if not _NAME.match(owner) or not _NAME.match(name):
        return None
    if len(parts) == 2:
        return Link("repository", f"https://github.com/{owner}/{name}", f"{owner}/{name}")
    kind, within = parts[2], tuple(parts[3:])
    if ".." in within:
        return None
    if kind == "tree" and within:
        return Link(
            "repository",
            f"https://github.com/{owner}/{name}/tree/{'/'.join(within)}",
            "/".join((owner, name, *within[1:])),
            within,
        )
    if kind in ("blob", "raw") and len(within) > 1:
        path = "/".join(url.path.strip("/").split("/")[3:])
        return Link(
            "page",
            f"https://github.com/{owner}/{name}/blob/{path}",
            within[-1],
            source=f"https://raw.githubusercontent.com/{owner}/{name}/{path}",
        )
    return None


def archives(link: Link) -> list[tuple[str, str]]:
    """Where the files of a repository are, and the folder in it that was asked for. Best guess first.

    A branch can have slashes in its name, so nobody can tell where it ends.
    """
    root = "/".join(link.address.split("/")[3:5])
    if not link.within:
        return [(f"https://codeload.github.com/{root}/tar.gz/HEAD", "")]
    return [
        (f"https://codeload.github.com/{root}/tar.gz/{'/'.join(link.within[:end])}", "/".join(link.within[end:]))
        for end in range(1, min(len(link.within), 4) + 1)
    ]
