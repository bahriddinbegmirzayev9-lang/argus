"""Which moments of a video are looked at."""

import numpy as np

from argus.files.moments import HEIGHT, WIDTH, choose


class Screen:
    """What a video shows, in the small pictures that are compared."""

    def __init__(self, seconds: int, paper: int = 245) -> None:
        self.shots = np.full((seconds // 2, HEIGHT, WIDTH), paper, np.uint8)
        self.noise = np.random.default_rng(1)

    def write(
        self, rows: tuple[int, int], start: int, end: int, seed: int, columns: tuple[int, int] = (6, 40)
    ) -> None:
        """Lines of words, from one second to another."""
        words = np.random.default_rng(seed).integers(40, 190, (rows[1] - rows[0], columns[1] - columns[0]))
        self.shots[start // 2 : end // 2, rows[0] : rows[1], columns[0] : columns[1]] = words

    def move(self, rows: slice, columns: slice) -> None:
        """Somebody who moves all the time."""
        part = self.shots[:, rows, columns]
        part[:] = self.noise.integers(0, 255, part.shape)

    def moments(self, most: int = 60) -> tuple[list[tuple[int, int, int]], int]:
        times = [number * 2000 for number in range(len(self.shots))]
        found, more = choose(times, self.shots, len(times) * 2000, most)
        return [(one.at_ms // 1000, one.until_ms // 1000, one.look_ms // 1000) for one in found], more


def test_a_slide_is_looked_at_when_it_is_complete() -> None:
    screen = Screen(60)
    screen.write((2, 5), 0, 30, seed=1)
    screen.write((8, 10), 10, 30, seed=2)
    screen.write((14, 16), 20, 30, seed=3)  # Three lines, one after the other.
    screen.write((2, 9), 30, 50, seed=4)
    screen.write((2, 5), 50, 60, seed=1)  # The first line once more, which says nothing new.
    assert screen.moments() == ([(0, 30, 28), (30, 50, 48)], 0)


def test_somebody_who_speaks_beside_the_slides_is_not_news() -> None:
    screen = Screen(400)
    screen.write((0, 2), 0, 400, seed=9, columns=(0, 64))  # The same on every slide.
    for number in range(4):
        screen.write((6, 6 + 5 * (number + 1)), number * 100, number * 100 + 100, seed=number)
    screen.move(slice(22, 36), slice(44, 64))
    found, _ = screen.moments()
    assert [(start, end) for start, end, _ in found] == [(0, 100), (100, 200), (200, 300), (300, 400)]
    # Alone, somebody who speaks is worth one look.
    speaker = Screen(400)
    speaker.write((0, 36), 0, 400, seed=5, columns=(0, 64))
    speaker.move(slice(8, 36), slice(20, 44))
    assert len(speaker.moments()[0]) == 1


def test_a_long_drawing_is_looked_at_in_between() -> None:
    board = Screen(600, paper=0)
    for number in range(16):
        board.write((number * 2, number * 2 + 1), number * 36, 600, seed=number)
    found, _ = board.moments()
    assert [start for start, _, _ in found] == sorted({start for start, _, _ in found}) and 3 <= len(found) <= 5
    assert found[-1][2] == 598


def test_a_film_is_not_looked_at_all_the_time() -> None:
    film = Screen(200)
    for number in range(20):
        film.write((0, 36), number * 10, number * 10 + 10, seed=number, columns=(0, 64))
    found, more = film.moments(most=5)
    assert (len(found), more) == (5, 15)


def test_the_way_from_one_slide_to_the_next_is_left_out() -> None:
    screen = Screen(24)
    screen.write((2, 9), 0, 10, seed=1)
    screen.write((2, 9), 12, 24, seed=2)
    screen.shots[5] = (screen.shots[4].astype(int) + screen.shots[6]) // 2  # One fades into the other.
    assert screen.moments() == ([(0, 12, 8), (12, 24, 22)], 0)
    # Black in between and at the end is nothing to look at.
    screen.shots[5], screen.shots[11] = 0, 0
    assert [start for start, _, _ in screen.moments()[0]] == [0, 12]


def test_a_picture_that_never_changes_is_looked_at_once() -> None:
    cover = Screen(300)
    cover.write((4, 20), 0, 300, seed=3)
    assert cover.moments() == ([(0, 300, 298)], 0)
    assert choose([], np.zeros((0, HEIGHT, WIDTH), np.uint8), 1000) == ([], 0)
