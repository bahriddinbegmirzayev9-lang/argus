"""Compares what an answer says with what is on the disk.

Small models above all say that they have written a file, and have not. No rule in their instructions keeps them from
it, but the files that an answer names can be looked for, in whatever language it is written.
"""

import re
from collections.abc import Sequence
from pathlib import PurePosixPath

from ..errors import AppError
from .places import Folder, Places

#: Kinds of files that are often written about, the longer of two that begin alike first.
_KINDS = (
    "csv|css|docx|doc|epub|html|htm|ini|jpeg|jpg|json|js|log|md|odt|pdf|png|pptx|py|rtf|sh|sql|svg|tex|toml|tsx|ts|txt|"
    "xlsx|xls|xml|yaml|yml"
)
#: Uzbek joins its endings to a name: "work/reja.txtga yozdim".
_ENDING = re.compile(rf"(\.(?:{_KINDS}))[a-zʻʼ’'-]*$", re.I)


def files_named(text: str, folders: Sequence[Folder]) -> list[str]:
    """Files in the open folders, by the names that models use for them."""
    labels = "|".join(re.escape(folder.label) for folder in folders)
    marked = re.findall(rf"`((?:{labels})/[^`\n]+)`", text, re.I)
    plain = re.findall(rf"(?<![\w/.-])((?:{labels})/[^\s`\"«»“”<>|*?()\[\],;]+)", text, re.I)
    names = (_ENDING.sub(r"\1", name.rstrip(".:!")) for name in (*marked, *plain))
    return list(dict.fromkeys(name for name in names if re.fullmatch(r"\.\w{1,8}", PurePosixPath(name).suffix)))


def not_there(places: Places, folders: Sequence[Folder], names: Sequence[str]) -> list[str]:
    """Those of these files that do not exist."""

    def missing(name: str) -> bool:
        try:
            return not places.find(folders, name).path.exists()
        except AppError:
            return False  # It is no place where anything could have been written.

    return [name for name in names if missing(name)]
