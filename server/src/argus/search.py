"""Text search that forgives spelling differences, in Uzbek, Russian and English.

Uzbek is typed with many different apostrophes (o'zbek, oʻzbek, o‘zbek) or none, in two alphabets, and with x
and h mixed up (Baxtiyor, Bahtiyor). Russian comes with or without ё. Text is simplified the same way before it
is stored and before it is searched: lower case, without accents and apostrophes, in Latin letters as Uzbek spells
them, with h for both x and h, and with ye for both ye and yo.

There are two ways to search. For words that the user types into a search field, all of them must occur, and
each also matches longer ones that start with it. For a question in plain words, `stems` leaves out what every
question contains and the endings, and `Rarity` says how much each remaining word tells.
"""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from functools import lru_cache
from typing import NamedTuple

from .chat.language import guess
from .schemas import Fragment

_APOSTROPHES = frozenset("'`´ʹʻʼʽˈ‘’‛′＇")
_WITHOUT_APOSTROPHES = dict.fromkeys(map(ord, _APOSTROPHES))
_WORD = re.compile(r"\w+")
_MOST_WORDS = 8
_AROUND = 60

_LATIN = {
    **dict(zip("абвгджзийклмнопрстуфхыэўқғҳx", "abvgdjziyklmnoprstufhieoqghh", strict=True)),
    **{"ч": "ch", "ш": "sh", "щ": "sh", "ю": "yu", "я": "ya", "ъ": "", "ь": ""},
}
#: After one of these, and at the start of a word, е and ё begin with a "y".
_OPEN = frozenset("аеёиоуыэюяўъьй")
#: Uzbek words that have ё after another consonant: дунё, дарё, бунёд.
_WITH_YO = ("дун", "дар", "бун")


def _simple(char: str) -> str:
    if char in _APOSTROPHES:
        return ""
    folded = char.casefold()
    if folded in _LATIN:
        return _LATIN[folded]
    if not folded.isascii():
        base = unicodedata.normalize("NFD", folded)[0]
        if base.isascii():
            return base
    return folded


def _letters(text: str) -> Iterator[tuple[int, str]]:
    """The simplified letters, each with the place it comes from. One letter can become two, or none."""
    before = " "
    for index, char in enumerate(text):
        folded = char.casefold()
        opens = before in _OPEN or not before.isalnum()
        match folded:
            case "е":
                yield index, "ye" if opens else "e"
            case "ё":
                yield index, "ye" if opens or text[max(0, index - 3) : index].casefold() in _WITH_YO else "e"
            case "о" | "o":  # Cyrillic and Latin. "ёрдам" is "yordam", but "ёжик" is often written "ежик".
                yield index, "e" if before in ("й", "y") else "o"
            case "ц":
                yield index, "ts" if before in _OPEN else "s"
            case _:
                yield index, _simple(char)
        before = folded


def simplify(text: str) -> str:
    return "".join(piece for _, piece in _letters(unicodedata.normalize("NFC", text)))


# Words typed into a search field


def words(query: str) -> list[str]:
    return _WORD.findall(simplify(query))[:_MOST_WORDS]


def match_expression(query: str) -> str | None:
    """An FTS5 query. Every word is quoted, so nothing the user types acts as an operator."""
    return _all_of(words(query)) or None


def _all_of(starts: Iterable[str]) -> str:
    return " ".join(f'"{start}"*' for start in starts)


class Way(NamedTuple):
    """One way to look for what somebody typed: an FTS5 query, and what the words begin with that it finds."""

    expression: str
    starts: tuple[str, ...]


def ways(query: str) -> list[Way]:
    """Every word as it was typed, and then without its ending: "ijara toʻlovi" also stands for "toʻlov"."""
    found = dict.fromkeys(starts for starts in (tuple(words(query)), stems(query)) if starts)
    return [Way(_all_of(starts), starts) for starts in found]


class _Hit(NamedTuple):
    left: int
    right: int
    word: str
    exact: bool


def _best(hits: list[_Hit]) -> int:
    """The match from which the most different words are in view, and whole words rather than beginnings."""

    def in_view(index: int) -> tuple[int, int]:
        limit = hits[index].left + 3 * _AROUND
        seen: set[str] = set()
        exact: set[str] = set()
        for hit in hits[index : index + 3 * _AROUND]:
            if hit.right > limit:
                break
            seen.add(hit.word)
            if hit.exact:
                exact.add(hit.word)
        return len(seen), len(exact)

    return hits[max(range(len(hits)), key=in_view)].left


def fragments(text: str, query: str, *, whole: bool = False) -> list[Fragment]:
    """The text around the best match, cut into parts that match and parts that do not."""
    return _marked(text, words(query), whole=whole)


def _marked(text: str, wanted: Iterable[str], *, whole: bool) -> list[Fragment]:
    text = " ".join(unicodedata.normalize("NFC", text).split())
    simple: list[str] = []
    origin: list[int] = []
    for index, piece in _letters(text):
        for letter in piece:
            simple.append(letter)
            origin.append(index)
    pattern = "|".join(re.escape(word) for word in sorted(wanted, key=len, reverse=True))
    hits: list[_Hit] = []
    if pattern:
        for match in re.finditer(rf"(?<!\w)({pattern})(\w*)", "".join(simple)):
            left, right = origin[match.start(1)], origin[match.end(1) - 1] + 1
            hits.append(_Hit(left, right, match[1], exact=not match[2]))
    start, end = 0, len(text)
    if not whole:
        start = _word_start(text, max(0, _best(hits) - _AROUND)) if hits else 0
        end = min(len(text), start + 4 * _AROUND)
    parts: list[Fragment] = []

    def add(piece: str, hit: bool) -> None:
        if piece:
            parts.append(Fragment(text=piece, hit=hit))

    at = start
    add("…" if start > 0 else "", False)
    for hit in hits:
        if hit.left < at or hit.right > end:
            continue
        add(text[at : hit.left], False)
        add(text[hit.left : hit.right], True)
        at = hit.right
    add(text[at:end] + ("…" if end < len(text) else ""), False)
    return parts


def _word_start(text: str, index: int) -> int:
    if index == 0:
        return 0
    space = text.find(" ", index)
    return space + 1 if 0 <= space < index + 20 else index


# Questions in plain words

#: Words that say nothing about what a question is about.
_COMMON = frozenset(
    simplify("""
    a an the is are was were be been being am do does did done doing have has had having will would shall should
    can could might must i me my mine we us our ours you your yours he him his she her hers it its they them
    their theirs this that these those who whom whose which what when where why how and or but if then else so
    because as of at by for with about against between into through during before after above below to from up
    down in out on off over under again once here there all any both each few more most other another some such
    no nor not only own same than too very just also please tell show give gives make makes write explain help
    long want need know think let lets get got like say said see use using used one two three four five six
    seven eight nine ten many much first last next new
    good better best hi hello hey thanks thank ok okay yes short briefly now today still ever yet really
    dont doesnt didnt isnt cant wont im ive ill id thats whats

    va ham yoki bilan uchun ammo lekin agar chunki bu shu u osha oʻsha ular biz siz sen men mening meni menga menda
    mendan bizning bizni bizga bizda sizning sizni sizga sizda sening seni senga uning uni unga unda undan nima
    nimani nimaga nimalar nimadir nega qanday qanaqa qaysi qayer qayerda qayerga qayerdan qachon qancha qanchalik
    nechta necha nechchi kim kimni kimga kimning kimlar bor bormi yoʻq yoʻqmi emas emasmi edi ekan ekanmi boʻldi
    boʻladi boʻladimi boʻlsa boʻlsin boʻlib boʻlgan boʻlishi boʻlish boʻlmaydi mumkin mumkinmi kerak kerakmi ber
    bering bergin berib bera berish ayt ayting aytib aytchi yoz yozing yozib yozgin yozish qil qiling qilib qilish
    qilsam qilsa qilaman qilsak qilay qilmoqchi qilgan qilingan tushuntir tushuntiring tushuntirib koʻrsat
    koʻrsating haqida haqda toʻgʻrisida esa juda eng endi hozir keyin oldin avval har hech bir biror biron
    baʼzi hamma hammasi barcha barchasi qisqa qisqacha iltimos salom assalomu assalom alaykum rahmat xayr
    qalay qalaysan qalaysiz yaxshi yaxshimi yaxshimisiz deb dedi degan shunday bunday unday yana faqat balki
    xuddi kabi orqali boʻyicha tomonidan bugun kerakli yordam top toping ol oling et eting och tilida yaxshiroq
    ishlaydi ishlaydimi ishlamaydi ishlamayapti ishlaydigan qandaysan qandaysiz mana ana
    deyilgan aytilgan yozilgan keltirilgan koʻrsatilgan ekanligi boʻlganda boʻlar
    chi ku mi ta tasi dona bitta ikkita uchta toʻrtta beshta kun kuni kunda kunga kunlar kunlari deyman olaman olib
    qoʻy qoʻying xohlayman istayman

    и в во не что он на я с со как а то все всё она так его но да ты к у же вы за бы по только ее её мне было вот
    от меня еще ещё нет о из ему теперь когда даже ну ли если уже или ни быть был него до вас нибудь опять уж вам
    ведь там потом себя ничего ей может они тут где есть надо ней для мы тебя тебе их чем была сам чтоб без будто
    чего раз тоже себе под будет ж тогда кто этот того потому этого какой какая какое какие каких совсем ним здесь
    этом один почти мой моя моё мои моего моей твой ваш наш тем чтобы нее сейчас были куда зачем всех можно при два
    об другой хоть после над больше тот через эти нас про всего них много разве эту свою этой перед иногда лучше
    чуть том нельзя такой им более конечно всю между это сколько почему напиши расскажи объясни скажи покажи
    помоги помогите пожалуйста привет здравствуй здравствуйте спасибо дай сделай хочу могу нужно нужен нужна
    коротко кратко очень хорошо одну одно две три четыре пять буду будем будут будете можем можете могут мог могла
    смогу хотел хотела хотим хотелось хочется хотите делать сделать нужны пусть кстати

    ва ҳам ёки билан учун аммо лекин агар чунки бу шу у ўша улар биз сиз сен мен менинг мени менга менда нима
    нега қандай қанақа қайси қаер қаерда қачон қанча нечта неча ким кимга кимнинг бор йўқ эмас эди экан бўлди
    бўлади бўлса бўлиб бўлган мумкин керак беринг бериб айтинг ёзинг ёзиб қилинг қилиб қилиш ҳақида жуда энг энди
    ҳозир кейин ҳар ҳеч бир барча ҳамма илтимос салом ассалому алайкум раҳмат яхши деб ҳамда бугун та таси дона
    кун куни кунда кунга кунлар кунлари
""").split()
)

#: "boʻlsam", "qilmoqchiman", "bersangiz": the verbs that Uzbek sentences are built with, in all their forms.
_AUXILIARY = re.compile(
    r"(?:bol|qil|ber|qoy)(?:ma)?(?:sa(?:m|ng|k|ngiz|lar)?|(?:ay|y)?(?:man|san|miz|siz|di|dimi|lar)|ar(?:mikan|mi)?"
    r"|gan(?:da|man|miz|di)?|i(?:sh(?:im|i|ga|ni|dan)?|b)|(?:di|di?m|dik|ding|dingiz)|moqchi(?:man|miz|siz|edim)?"
    r"|ay|aylik|ing|inglar|guncha|gach)$"
)

# Endings, as they look after `simplify`. Uzbek ones follow each other, so they are taken off one by one.
_UZBEK_ENDINGS = re.compile(
    r"(?:ning|gacha|dagi|digan|moqchi|ingiz|imiz|larni|yap|gan|kan|qan|dan|lar|lik|man|san|miz|siz|gin|sin|chi|cha"
    r"|mas|dek|ing|ish|ga|ka|qa|da|ni|di|ti|sa|li|si|im|ib|(?<=[aiou])(?:ngiz|ng|m|sh|b)|(?<=[aei])y|(?<=[^aeiou])i)$"
)
_RUSSIAN_ENDING = re.compile(
    r"(?:iyami|iyah|iyam|iyey|yami|ami|imi|yah|yam|yego|ogo|ego|yemu|omu|emu|yaya|aya|yuyu|uyu|yeye|oye|iye|iya|iyu"
    r"|tsya|lsya|las|los|lis|yesh|esh|ish|yete|ete|ite|yut|yat|yet|yem|yey|yev|ah|am|ih|im|om|em|ov|ev|oy|ey|iy"
    r"|la|lo|li|ye|ya|yu|a|e|i|o|u|l|y)$"
)
#: "работать", "учиться". Told by the soft sign, which nouns such as "отчёт" and "салат" do not have.
_INFINITIVE = re.compile(r"(?:ya|ye|[aeiou])?t(?:sya)?$")
_CYRILLIC = re.compile("[\u0400-\u04ff]")
_UZBEK_CYRILLIC = re.compile("[ўқғҳЎҚҒҲ]")
_ENGLISH_SIGNS = frozenset(
    simplify("""
    the is are was were be been of and to in into for with from by about my your i you we it this that what how why
    who when where which does do did can could should would will has have not more any
""").split()
)
_SHORTEST = 3
_MOST_QUESTIONS = 4
_SHORT_NOUNS = frozenset(("uy", "oy", "ot", "it", "un"))


def _uzbek(word: str) -> str:
    for _ in range(5):
        shorter = _UZBEK_ENDINGS.sub("", word)
        if shorter in _SHORT_NOUNS:
            return shorter
        if shorter == word or len(shorter) < _SHORTEST:
            break
        word = shorter
    return word[:-1] if len(word) > 5 and word.endswith("a") else word


def _russian(word: str, written: str) -> str:
    ending = _INFINITIVE if written.casefold().endswith(("ть", "ться")) else _RUSSIAN_ENDING
    shorter = ending.sub("", word)
    return shorter if len(shorter) >= _SHORTEST else word


def _english(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    for ending in ("sses", "hes"):
        if word.endswith(ending):
            return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")) and len(word) > _SHORTEST:
        word = word[:-1]
    for ending in ("ing", "ed", "ly"):
        shorter = word.removesuffix(ending)
        if shorter != word and len(shorter) >= _SHORTEST and re.search("[aeiouy]", shorter):
            word = shorter
            if len(word) > _SHORTEST and word[-1] == word[-2] and word[-1] not in "lsz":
                word = word[:-1]
            break
    return word[:-1] if word.endswith("e") and len(word) > _SHORTEST else word


@lru_cache(maxsize=8192)
def stems(text: str) -> tuple[str, ...]:
    """What the text is about: its words without endings and without those that every question contains."""
    text = unicodedata.normalize("NFC", text)
    simple = [(word, simplify(word)) for word in re.findall(r"\w+(?:[ʻʼ'‘’`´]\w+)*", text)]
    language = guess(text) or ""
    signs = sum(word in _ENGLISH_SIGNS for _, word in simple)
    in_english = language == "English" or (not language and signs >= max(1, len(simple) / 8))
    uzbek_cyrillic = language.startswith("Uzbek") or _UZBEK_CYRILLIC.search(text) is not None
    found: list[str] = []
    for word, plain in simple:
        if plain in _COMMON or (len(plain) < 2 and not plain.isdigit()) or _AUXILIARY.match(plain):
            continue
        if plain.isdigit():
            found.append(plain)
        elif _CYRILLIC.search(word):
            found.append(_uzbek(plain) if uzbek_cyrillic else _russian(plain, word))
        else:
            found.append(_english(plain) if in_english else _uzbek(plain))
    return tuple(dict.fromkeys(found))


def questions(text: str) -> list[str]:
    """A message can ask several things at once. Its sentences, if there are several that say something."""
    sentences = [one for one in re.split(r"(?<=[?!.…])\s+|\n+", text.strip()) if len(stems(one)) > 1]
    if len(sentences) > _MOST_QUESTIONS:
        sentences = [one for one in sentences if one.endswith("?")][:_MOST_QUESTIONS]
    return sentences if len(sentences) > 1 else []


def cue_stems(cues: Iterable[str]) -> tuple[str, ...]:
    """The stems of single words in any language. Each word is read in every way that its letters allow."""
    found: dict[str, None] = {}
    for cue in cues:
        for word in _WORD.findall(unicodedata.normalize("NFC", cue).translate(_WITHOUT_APOSTROPHES)):
            plain = simplify(word)
            if plain in _COMMON or len(plain) < 2:
                continue
            other = _russian(plain, word) if _CYRILLIC.search(word) else _english(plain)
            found |= dict.fromkeys((_uzbek(plain), other))
    return tuple(found)


def likeness(a: str, b: str) -> float:
    """1 for the same stem, less the more the ends differ, and 0 for different words."""
    if a == b:
        return 1.0
    shared = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        shared += 1
    share = shared / max(len(a), len(b))
    # "Amir" is not "Amina", and "work" is not "word", so short words have to be the same.
    return share if shared > _SHORTEST and share >= 0.7 and not a.isdigit() and not b.isdigit() else 0.0


class Rarity:
    """How much a word says: one that occurs in every text of the collection says little."""

    def __init__(self, texts: int, containing: Mapping[str, int], *, least: int = 10) -> None:
        # In a small collection every word would seem common, so the scale begins at `least` texts.
        self._texts = max(least, texts)
        self._containing = containing

    @classmethod
    def of(cls, collection: Iterable[Iterable[str]], *, least: int = 10) -> "Rarity":
        texts = [frozenset(found) for found in collection]
        return cls(len(texts), Counter(stem for found in texts for stem in found), least=least)

    def __call__(self, stem: str) -> float:
        # A word that occurs nowhere says no more than one that occurs once.
        return math.log((self._texts + 1) / (max(1, self._containing.get(stem, 0)) + 0.5))


def weight(stem: str) -> float:
    """The same number in a question and a text is often chance."""
    return 0.5 if stem.isdigit() else 1.0


def met(question: Sequence[str], text: Collection[str]) -> dict[str, float]:
    """The words of a question that the text contains, each with how alike the two are."""
    found = {stem: max((likeness(stem, other) for other in text), default=0.0) for stem in question}
    return {stem: like for stem, like in found.items() if like}


def any_of(question: Sequence[str]) -> str | None:
    """An FTS5 query for texts that contain at least one of these stems."""
    return " OR ".join(f'"{stem}"*' for stem in question) if question else None


def around(text: str, question: Sequence[str], *, whole: bool = False) -> list[Fragment]:
    """Like `fragments`, for the stems of a question."""
    return _marked(text, question, whole=whole)
