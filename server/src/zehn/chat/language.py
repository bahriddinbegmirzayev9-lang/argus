"""Guesses whether a message is in Uzbek, Russian or English.

Models tend to stay in the language a conversation began in, or slip into that of the system prompt, whatever it
says. A short note next to the message fixes that (measured with Qwen3 4B: from 12 of 21 right to all of them; with
DeepSeek-V4.1-Flash: from 117 of 120). A wrong note is worse than none, so an unclear case gives None.

A word or an ending that belongs to one of the languages is a sure sign and enough by itself. One that also
occurs elsewhere ("men", or the "-lar" of "dollar" and the "-ning" of "morning") only supports other signs.
"""

import re

type Language = str

_SURE = 2.0
_MAYBE = 1.0
_HINT = 0.5

_IGNORED = re.compile(r"```.*?(?:```|$)|`[^`]*`|https?://\S+|\S+@\S+", re.S)
_WORD = re.compile(r"[^\W\d_]+(?:[ʻʼ'‘’`][^\W\d_]+)*")
#: Letters of other languages, for which there is no note.
_FOREIGN_LATIN = re.compile("[çğışöüəñßäåøæœéèêëàùîïôáíóúâãõčćžšđłńśźżőűț]")
_FOREIGN_CYRILLIC = re.compile("[әңөүұһіїєґӣӯҷ]")


def _set(words: str) -> frozenset[str]:
    return frozenset(words.split())


_ENGLISH = _set("""
    the is are was were be been am do does did don't doesn't didn't isn't can't won't it's i'm i've i'll let's
    have has had what how why who when where which whose you your yours can could would should will must may
    please of to and in for my me mine we us our they them their he she his her its this that these those there
    here with without from into about over under between after before because if or but not no yes as at by
    than then too very just only also some any all more most other another every each both few many much one
    two three first last next make made write read explain give tell show find get got go going want need like
    love know think say said use using try help fix check open close create change add remove delete
    translate summarize continue compare describe list show answer stop start play send call remind buy
    good better best great nice bad wrong right new old big small short shorter long longer simple easy hard
    hello hi hey thanks thank sorry okay sure morning afternoon evening night today tomorrow yesterday now
    word words book books song songs movie price weather food people man woman human game games house money time
    day week month year years water language english learning
""")
#: Words that people also use in the other two languages, above all names of technical things.
_ENGLISH_MAYBE = _set("""
    a an it on so up out off run code file files text name names idea ideas app web site video photo music email bug
    test data error script program computer internet link chat plan menu age war rate rates loan server menu
    gift story letter report grammar visa
""")

_UZBEK = _set("""
    bu shu osha shunda shuni shunga shunday bunday unday bular ular siz nima nma nimani nimaga nimadir nega
    necha nechta nechi qanday qanaqa qaysi qancha qachon qacon qayer qayerda qayerga qayerdan qani qalay qalaysan
    qalaysiz qalesan qalesiz uchun bilan kerak kere kerakli salom assalomu assalom alaykum rahmat raxmat yaxshi
    yaxshimi yaxshimisiz iltimos menga manga meni mening menda senga sanga seni sening bizga bizni bizning sizga
    sizni sizning unga uni uning haqida haqda yoq emas emasmi lekin ammo yoki agar bir ikki besh olti yetti
    sakkiz juda hozir bugun ertaga kechqurun keyin oldin avval endi hamma hammasi hammasini barcha
    yoz yozib yozing yozgan ber bering berib berdi bergin ayt aytib ayting aytchi tushuntir tushuntiring qil
    qiling qilib qilish qilma qoy olib tashla yubor korsat korsating ochir ozgartir qosh qoshib tuzat tekshir
    eslat boshla boshlang davom tarjima qayta toping oqi hisobla solishtir mumkin mumkinmi boladi bolmaydi
    boldi bolmadi bolsa bolib bolar bormi tilida tiliga ozbek ozbekcha inglizcha ruscha ingliz matn matnni savol
    savolga javob javobni soz sozni kitob kitobni faylni xato xatoni rasm rasmni rasmda kod kodni nom ismi ismim
    mayli xop xayrli zor ozi ozim ozing kun kuni soat pul narxi ming som yangi eski katta kichik
    qara qarab qarang toxtat toxta toxtab ornat ornatib dasturni dasturini oynani oynasini papkani papkasini papkaga
    papkada qisqa uzun keldi ketdi bordi qildi aytdi dedi berdi tushundim tushunmadim kechir kechirasiz iltimosim
""")
_UZBEK_MAYBE = _set("va men sen biz kim ham bor deb edi eng ol top gap ish et och uch ha kecha yana har u on")
_UZBEK_ENDING = re.compile(
    r"(?:lar(?:ni|ga|da|dan|dagi|ning|im|imiz|ingiz)|dagi|[ai]miz|[ai]ngiz|yap(?:man|san|ti|miz|siz)"
    r"|moq(?:da|chi|chiman|chimiz)|a(?:man|san|siz)|a(?:yman|ysan|ymiz|ysiz)|ma(?:di|dim|gan|yapti)"
    r"|(?:di|gan|siz|miz|man|san|ak|or)mi|[a-z]{3}adi|[aeio]ydi|[aiou]sini|[ai]mni|[a-z]{3}gacha|roq|roqqa"
    r"|ish(?:ni|ga|da|dan|im)|ib(?:man|san|di|miz)|kanman|chimisan)$"
)
_UZBEK_HINT = re.compile(r"(?:lar|lari|ning|man|mi|dan|dir|ni|ga|da|gan|ib|cha|lik|di)$")
#: They end like Uzbek words but are not.
_LOOKALIKES = _set("""
    shaman layman cayman highwayman railwayman drayman hasan jihadi baghdadi nomadi madagascan dormi amadi
    bahaman aman oman
""")
# Oʻ and gʻ. Typed with an ordinary apostrophe they can be mistaken for "king's", "O'Connor" and "o'clock".
_UZBEK_LETTER = re.compile(r"[oOgG](?:[ʻʼ]|['‘’`](?!s\b|clock)(?=[a-z]))")

_RUSSIAN = _set("""
    и в не на что это эта этот эти этого как я ты вы мы он она оно они с со по для из у к о об от до но а или
    если где когда почему зачем кто чем чего какой какая какое какие сколько можно можешь можете мне меня мной
    мой моя моё мои твой ваш нам нас вас тебя тебе его её их ему ей привет здравствуй здравствуйте спасибо
    пожалуйста расскажи напиши объясни сделай есть был была было быть так же только про чтобы нет да ну ещё
    еще уже очень всё все надо нужно хочу могу скажи покажи помоги найди дай давай открой закрой проверь
    переведи исправь придумай сократи продолжай ответь напомни посчитай сравни составь один одна одно два две
    три сегодня завтра вчера сейчас потом тут там здесь текст ошибка ошибку код русском английском
""")
_RUSSIAN_ENDING = re.compile(r"(?:ть|ться|ешь|ишь|йте|ого|ому|ый|ая|ые|ых|ым|ями|ость|ение|ция|цию)$|[щы]")

_UZBEK_CYRILLIC = _set("""
    бу шу шунда шундай бундай сиз улар нима нега неча нечта качон каерда учун билан керак салом ассалому
    ассалом алайкум рахмат яхши яхшими илтимос менга мени менинг сенга сени сенинг бизга сизга сизнинг унга
    унинг эмас лекин аммо ёки агар бир икки беш жуда хозир бугун эртага кейин энди ёз ёзиб беринг бериб айт
    айтиб тушунтир мумкин мумкинми булади булса давом таржима матн матнни савол жавоб хато хатони файлни майли
    очиб килиб килинг кил курсат топинг текшир
""")
_UZBEK_CYRILLIC_MAYBE = _set("ва мен сен биз ким бор хам энг бер топ оч эт йук ака ука иш")
_UZBEK_CYRILLIC_ENDING = re.compile(r"(?:лар(?:ни|га|да|дан|нинг)|нинг|[аи]миз|[аи]нгиз|япман|япти|яписиз|моқда)$")


def _score(
    words: list[str],
    sure: frozenset[str],
    maybe: frozenset[str] = frozenset(),
    ending: re.Pattern[str] | None = None,
    hint: re.Pattern[str] | None = None,
) -> float:
    total = 0.0
    for word in words:
        if word in sure or (ending and word not in _LOOKALIKES and ending.search(word)):
            total += _SURE
        elif word in maybe:
            total += _MAYBE
        elif hint and hint.search(word):
            total += _HINT
    return total


def guess(text: str) -> Language | None:
    found = _WORD.findall(_IGNORED.sub(" ", text))
    words = [word.lower() for word in found]
    if not words:
        return None
    joined = "".join(words)
    cyrillic = sum("\u0400" <= char <= "\u04ff" for char in joined)
    plain = [re.sub(r"[ʻʼ'‘’`]", "", word) for word in words]
    if cyrillic > len(joined) * 0.7:
        if _FOREIGN_CYRILLIC.search(joined):
            return None
        if re.search("[ўқғҳ]", joined):
            return "Uzbek, in Cyrillic letters"
        uzbek = _score(plain, _UZBEK_CYRILLIC, _UZBEK_CYRILLIC_MAYBE, _UZBEK_CYRILLIC_ENDING)
        return _clear(
            {"Russian": _score(plain, _RUSSIAN, ending=_RUSSIAN_ENDING), "Uzbek, in Cyrillic letters": uzbek}
        )
    if cyrillic > len(joined) * 0.1 or _FOREIGN_LATIN.search(joined):
        return None
    english = _score([word.replace("’", "'") for word in words], _ENGLISH, _ENGLISH_MAYBE)
    uzbek = _score(plain, _UZBEK, _UZBEK_MAYBE, _UZBEK_ENDING, _UZBEK_HINT)
    uzbek += _SURE * sum(bool(_UZBEK_LETTER.search(word)) for word in found)
    return _clear({"English": english, "Uzbek": uzbek})


def _clear(scores: dict[Language, float]) -> Language | None:
    """The winner, if it has a sure sign and is well ahead."""
    (first, high), (_, low) = sorted(scores.items(), key=lambda item: -item[1])
    return first if high >= _SURE and high >= 2 * low else None


def note(text: str, always: str | None = None) -> str:
    """Reminds a model of the language of its answer: the user's usual choice, or that of the message."""
    language = always or guess(text)
    if not language:
        return ""
    return f"\n\n[Answer in {language}, also in remarks between steps, unless the message asks for another language.]"
