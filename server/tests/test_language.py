import pytest

from argus.chat.language import guess, note


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("Salom! Oʻzing haqingda aytib ber.", "Uzbek"),
        ("Python nima?", "Uzbek"),
        ("Menga o'zbek tilida qisqa hikoya yozib ber", "Uzbek"),
        ("Kompyuterimdagi fayllarni qanday tartiblasam boʻladi?", "Uzbek"),
        ("Можешь открыть для меня сайт kun.uz?", "Russian"),
        ("Сколько будет 15% от 240?", "Russian"),
        ("Привет!", "Russian"),
        ("What is the tallest mountain on Earth?", "English"),
        ("Fix this:\n```python\nmen = bir\n```\nWhy does it fail?", "English"),
        ("Менга қисқа ҳикоя ёзиб беринг", "Uzbek, in Cyrillic letters"),
        ("Салом, яхшимисиз? Нима гап", "Uzbek, in Cyrillic letters"),
    ],
)
def test_clear_cases(text: str, language: str) -> None:
    assert guess(text) == language


#: Everyday messages, also typed without the proper letters. The word lists were not made from the last ten or
#: so of each, so these show how it does with new ones.
EVERYDAY = {
    "Uzbek": """
        davom etaver sen qacon deseng shunda apisini sotib olaman | Xatoni top | Faylni och | Ha, mayli
        Yo'q, unday emas | Sovgʻaga uchta gʻoya ber | rasmni korsat | manga yordam kere | qayta yoz | Kim keldi?
        python code yoz | Dollar kursi qancha? | Shu matnni tarjima qil: good morning | 5 ni 9 ga koʻpaytir
        Parijga sayohat rejasini tuz | Boshligimga xat yoz | iPhone bilan Samsungni solishtir | Chiroqni ochir
        Batafsilroq ayt | Kasalman nima qilay | Internet ishlamayapti | Bolalar uchun ertak | Tushunmayapman
        Quyosh panellari qancha turadi | Bozor narxlari | Rim imperiyasi tarixi | Osh retsepti | Qaytar
    """,
    "English": """
        Good morning | Fix the bug | Hello | Make it shorter | Deep learning | Machine learning basics
        Translate to Uzbek: xayrli tong | Popular songs | German food | Angular tutorial | VA loan rates
        Kim Kardashian age | Ham sandwich recipe | Stephen King's best novels | O'Reilly books | Human rights
        Cayman Islands weather | 5 o'clock meeting | Uganda flag | Men's shoes | Chicago's weather | mkdir command
        Plan a trip to Paris | Capital of France | Roman Empire history | Batman vs Superman | Who are you?
        Say it again | Solar panels cost | Turn off the lights | Morning routine | Burning calories | Catan rules
    """,
    "Russian": """
        Ответь одним словом: 3+4? | Продолжай | Сократи этот текст | Открой файл отчёт | Да, давай
        Помоги написать резюме | Нет, не так | Сделай короче | Почему небо голубое?
        Посчитай площадь круга | Лучшая пицца рядом | Смысл жизни | Курс доллара сегодня | Рецепт борща
        Интернет не работает | Телефон завис | Расскажи сказку | Столица Франции | Я заболел, что делать
    """,
    "Uzbek, in Cyrillic letters": """
        Давом эт | Файлни оч | Хатони топ | Раҳмат, тушундим | Ака, салом, ишлар қалай? | Матнни таржима қил
        Осмон нега кўк? | Менга ёрдам бер | Яхши, рахмат
    """,
}


@pytest.mark.parametrize("language", EVERYDAY)
def test_everyday_messages_are_mostly_recognised_and_never_mistaken(language: str) -> None:
    texts = [text.strip() for line in EVERYDAY[language].splitlines() for text in line.split("|") if text.strip()]
    guesses = {text: guess(text) for text in texts}
    assert {text: found for text, found in guesses.items() if found not in (language, None)} == {}
    assert sum(found == language for found in guesses.values()) >= len(texts) * 0.55


@pytest.mark.parametrize(
    "text",
    [
        "npm run build",
        "Merhaba, nasılsın?",
        "¿Cómo estás?",
        "Guten Morgen",
        "Салом алейкум ака ҷон",
        "",
        "42",
        "ok",
        "```python\nprint('the')\n```",
        "https://example.com/the/is",
        "Қалайсың, әңгіме айт",
        "Слава",
    ],
)
def test_unclear_cases_say_nothing(text: str) -> None:
    assert guess(text) is None and note(text) == ""
