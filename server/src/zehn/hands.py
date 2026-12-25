"""The files with which the page finds hands and faces in the camera's pictures.

They come from Google, who made them for MediaPipe (Apache License 2.0). Each is fetched once, when the user asks for
it, and then given to the page by this server. The page looks at the pictures itself, so none of them comes here.
"""

from pathlib import Path
from typing import Literal

from .exactly import Exact, bring
from .schemas import HandModel

type Part = Literal["hand", "face"]

SOURCE = "storage.googleapis.com"
_FOLDER = f"https://{SOURCE}/mediapipe-models"
#: The site itself says which content they have, in the header `x-goog-hash`.
MODELS: dict[Part, Exact] = {
    "hand": Exact(
        "hand_landmarker.task",
        f"{_FOLDER}/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
        7_819_105,
        "md5:15318430ea3851670fe9914116a9cfad",
    ),
    "face": Exact(
        "face_landmarker.task",
        f"{_FOLDER}/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
        3_758_596,
        "md5:b0e7274907a1644404fef66b28dd6d85",
    ),
}


class CameraModel:
    def __init__(self, folder: Path, part: Part) -> None:
        self._folder = folder
        self._part = part

    @property
    def _file(self) -> Exact:
        return MODELS[self._part]

    @property
    def path(self) -> Path:
        return self._folder / self._file.name

    def look(self) -> HandModel:
        file = self._file
        return HandModel(name=file.name, source=SOURCE, size=file.size, installed=file.lies_in(self._folder))

    async def install(self) -> HandModel:
        await bring(self._file, self._folder)
        return self.look()

    def remove(self) -> HandModel:
        self.path.unlink(missing_ok=True)
        return self.look()
