"""How similar two texts have to be, so that they mean something similar.

Every model that turns texts into vectors has its own idea of near and far. So each one is first shown texts of which
it is known what belongs together: ten facts, each asked and answered in three languages. What it says about them
gives the scale for everything else, and a model that cannot tell them apart is not used.

Two texts in the same language are always a little alike, and small models see little more than that in a language
that they hardly know. So what all texts in a language have in common is taken away first.
"""

import base64
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import product

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel

from ..schemas import OwnLanguage
from .finding import ENOUGH
from .order import own_language

type Vectors = NDArray[np.float32]

#: Questions and passages about the same thing, in Uzbek, Russian and English.
FACTS: tuple[tuple[tuple[str, str], tuple[str, str], tuple[str, str]], ...] = (
    (
        (
            "Oʻsimliklar kislorodni qanday hosil qiladi?",
            "Barglardagi xlorofill quyosh nurini yutadi va suv bilan karbonat angidriddan shakar hosil qiladi. "
            "Shunda havoga kislorod ajraladi.",
        ),
        (
            "Как растения выделяют кислород?",
            "Хлорофилл в листьях поглощает солнечный свет и создаёт сахар из воды и углекислого газа. "
            "При этом в воздух выходит кислород.",
        ),
        (
            "How do plants make oxygen?",
            "Chlorophyll in the leaves absorbs sunlight and builds sugar from water and carbon dioxide. "
            "Oxygen is released into the air.",
        ),
    ),
    (
        (
            "Yurak bir daqiqada necha marta uradi?",
            "Sogʻlom katta odamning yuragi tinch turganda daqiqasiga 60 dan 100 martagacha qisqaradi.",
        ),
        (
            "Сколько ударов в минуту делает сердце?",
            "У здорового взрослого человека в покое сердце сокращается от 60 до 100 раз в минуту.",
        ),
        (
            "How often does the heart beat in a minute?",
            "In a healthy adult at rest the heart contracts between 60 and 100 times a minute.",
        ),
    ),
    (
        (
            "Nega narxlar oshib boradi?",
            "Muomaladagi pul tovarlardan tezroq koʻpaysa, uning qadri tushadi va hamma narsa qimmatlashadi.",
        ),
        (
            "Почему растут цены?",
            "Если денег в обращении становится больше быстрее, чем товаров, они обесцениваются, и всё дорожает.",
        ),
        (
            "Why do prices rise?",
            "When money in circulation grows faster than goods, it loses value and everything gets more expensive.",
        ),
    ),
    (
        (
            "Kredit foizi qanday hisoblanadi?",
            "Bank har oy qolgan qarzning maʼlum qismini ustama qilib oladi, shuning uchun qarz kamaygan sari "
            "ustama ham kamayadi.",
        ),
        (
            "Как рассчитываются проценты по кредиту?",
            "Каждый месяц банк берёт определённую долю от остатка долга, поэтому с уменьшением долга "
            "уменьшается и переплата.",
        ),
        (
            "How is the interest on a loan calculated?",
            "Every month the bank charges a certain share of the remaining debt, so the charge falls as the debt "
            "is paid off.",
        ),
    ),
    (
        (
            "Ulugʻbek rasadxonasi qachon qurilgan?",
            "Samarqanddagi rasadxona 1420-yillarda bunyod etilgan, unda mingdan ortiq yulduzning oʻrni oʻlchangan.",
        ),
        (
            "Когда построили обсерваторию Улугбека?",
            "Обсерваторию в Самарканде возвели в 1420-х годах, там измерили положение более тысячи звёзд.",
        ),
        (
            "When was the observatory of Ulugh Beg built?",
            "The observatory in Samarkand was erected in the 1420s. More than a thousand stars were measured there.",
        ),
    ),
    (
        (
            "Ipak yoʻlidan nimalar tashilgan?",
            "Savdo karvonlari Xitoydan gʻarbga mato, ziravor va qogʻoz olib borgan, ular bilan birga bilimlar ham "
            "tarqalgan.",
        ),
        (
            "Что возили по Шёлковому пути?",
            "Торговые караваны везли из Китая на запад ткани, пряности и бумагу, а вместе с ними "
            "распространялись и знания.",
        ),
        (
            "What was carried along the Silk Road?",
            "Trade caravans brought cloth, spices and paper from China to the west, and knowledge spread with them.",
        ),
    ),
    (
        (
            "Operativ xotira nima uchun kerak?",
            "Ishlab turgan dasturlar va ularning maʼlumotlari kompyuterning RAM qismida turadi. Tok oʻchsa, "
            "undagi hamma narsa yoʻqoladi.",
        ),
        (
            "Для чего нужна оперативная память?",
            "Запущенные программы и их данные находятся в RAM компьютера. Когда питание отключается, всё в ней "
            "пропадает.",
        ),
        (
            "What is main memory for?",
            "Running programs and their data are held in the computer's RAM. When the power goes off, everything in "
            "it is lost.",
        ),
    ),
    (
        (
            "Ishonchli parol qanday boʻladi?",
            "Har bir sayt uchun boshqa-boshqa va uzun maxfiy soʻz tanlang, uni hech kimga aytmang.",
        ),
        (
            "Каким должен быть надёжный пароль?",
            "Для каждого сайта выбирайте своё длинное секретное слово и никому его не сообщайте.",
        ),
        (
            "What makes a good password?",
            "Choose a long secret word, another one for every site, and never tell it to anybody.",
        ),
    ),
    (
        (
            "Xamir nega koʻpchiydi?",
            "Achitqi undagi shakarni yeb, gaz chiqaradi, uning pufakchalari esa boʻlajak nonni koʻtaradi.",
        ),
        (
            "Почему поднимается тесто?",
            "Дрожжи поедают сахар в муке и выделяют газ, а его пузырьки поднимают будущий хлеб.",
        ),
        (
            "Why does dough rise?",
            "Yeast eats the sugar in the flour and gives off gas, whose bubbles lift the future bread.",
        ),
    ),
    (
        (
            "Ijara haqini qachon toʻlash kerak?",
            "Kvartirada turuvchi har oyning beshinchi kunigacha uy egasiga kelishilgan summani beradi.",
        ),
        (
            "Когда нужно вносить арендную плату?",
            "Жилец передаёт хозяину квартиры оговорённую сумму до пятого числа каждого месяца.",
        ),
        (
            "When does the rent have to be paid?",
            "The tenant hands the agreed sum to the owner of the flat by the fifth day of every month.",
        ),
    ),
)
QUESTIONS = tuple(question for fact in FACTS for question, _ in fact)
PASSAGES = tuple(passage for fact in FACTS for _, passage in fact)
#: In the order of the facts.
_IN: tuple[OwnLanguage, ...] = ("uz", "ru", "en")
_LANGUAGES = len(_IN)

#: Of twenty texts that have nothing to do with each other, one is as near as this.
_BY_CHANCE = 0.95
#: So many of those that belong together have to be nearer than that.
_TELLS_APART = 0.6
#: Where between "by chance" and "certainly" something is near enough to be used.
_NEAR_ENOUGH = 0.35
_CERTAINLY = 0.9


@dataclass(frozen=True, slots=True)
class Range:
    """From what is near by chance to what is certainly about the same thing."""

    chance: float
    sure: float

    def strength(self, near: NDArray[np.float32]) -> NDArray[np.float32]:
        """The same scale as for words: from `ENOUGH` on, something is good enough to be used."""
        share = (near - self.chance) / (self.sure - self.chance)
        below = share / _NEAR_ENOUGH * ENOUGH
        above = ENOUGH + (share - _NEAR_ENOUGH) / (1 - _NEAR_ENOUGH) * (_CERTAINLY - ENOUGH)
        found: NDArray[np.float32] = np.clip(np.where(share < _NEAR_ENOUGH, below, above), 0, 1).astype(np.float32)
        return found


class Scale(BaseModel):
    """What was measured for one model. It is kept, because the model stays the same."""

    model: str = ""
    #: A question and a passage that answers it, and two statements that say the same.
    asked: tuple[float, float] | None = None
    said: tuple[float, float] | None = None
    #: What questions, and what statements, have in common in each language.
    questions: str = ""
    statements: str = ""

    def question(self, vector: Vectors, text: str) -> Vectors:
        return _without(_unpacked(self.questions), vector, [text])

    def statement(self, vectors: Vectors, texts: Sequence[str]) -> Vectors:
        return _without(_unpacked(self.statements), vectors, texts)


def _packed(common: Vectors) -> str:
    return base64.b64encode(common.astype("<f2").tobytes()).decode()


def _unpacked(common: str) -> Vectors:
    return np.frombuffer(base64.b64decode(common), "<f2").reshape(_LANGUAGES, -1).astype(np.float32)


def _common(vectors: Vectors) -> Vectors:
    """The middle of all texts in Uzbek, in Russian, and in English."""
    return np.stack([vectors[place::_LANGUAGES].mean(axis=0) for place in range(_LANGUAGES)])


def _without(common: Vectors, vectors: Vectors, texts: Sequence[str]) -> Vectors:
    if common.shape[1] != vectors.shape[1]:
        return vectors
    everywhere = common.mean(axis=0)
    languages = [own_language(text) for text in texts]
    return normal(vectors - np.stack([common[_IN.index(one)] if one else everywhere for one in languages]))


def normal(vectors: list[list[float]] | Vectors) -> Vectors:
    """All of the same length, so that only their directions count."""
    found = np.asarray(vectors, np.float32)
    lengths = np.linalg.norm(found, axis=1, keepdims=True)
    return (found / np.where(lengths > 0, lengths, 1)).astype(np.float32)


def measure(model: str, questions: Vectors, passages: Vectors) -> Scale:
    """The scale of a model, from its vectors for `QUESTIONS` and `PASSAGES`."""
    asked = _range(_near(questions, passages), itself=True)
    said = _range(_near(passages, passages), itself=False)
    return Scale(
        model=model,
        asked=(asked.chance, asked.sure) if asked else None,
        said=(said.chance, said.sure) if said else None,
        questions=_packed(_common(questions)),
        statements=_packed(_common(passages)),
    )


def _near(some: Vectors, others: Vectors) -> Vectors:
    """How near they are to each other, without what their languages have in common. That is found out from the
    other facts each time, because the texts of a library are not among those either.
    """
    found = np.zeros((len(some), len(others)), np.float32)
    facts = range(len(some) // _LANGUAGES)
    for a, b in product(facts, repeat=2):
        rest = np.repeat([fact not in (a, b) for fact in facts], _LANGUAGES)
        mine, theirs = (slice(fact * _LANGUAGES, (fact + 1) * _LANGUAGES) for fact in (a, b))
        found[mine, theirs] = (
            normal(some[mine] - _common(some[rest])) @ normal(others[theirs] - _common(others[rest])).T
        )
    return found


def _range(near: Vectors, *, itself: bool) -> Range | None:
    related, others = [], []
    for (a, b), value in zip(product(range(len(near)), repeat=2), near.ravel(), strict=True):
        if a // _LANGUAGES != b // _LANGUAGES:
            others.append(float(value))
        elif itself or a != b:
            related.append(float(value))
    chance, sure = float(np.quantile(others, _BY_CHANCE)), float(np.median(related))
    told = np.mean(np.asarray(related) > chance)
    return Range(chance, sure) if sure > chance and told >= _TELLS_APART else None
