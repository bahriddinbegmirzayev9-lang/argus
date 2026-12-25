"""Tools that look into what Argus knows already: the library, the memory, and earlier conversations.

What only models on this computer may read is kept from all others here too. A model is told that something was
withheld, and nothing else about it.
"""

from datetime import datetime
from functools import partial
from typing import Annotated, Any

from pydantic import Field

from ..chat import material, store
from ..chat.prompt import written_date
from ..common import Connection, shorten
from ..db import Database
from ..errors import AppError, ErrorCode
from ..knowledge import sources
from ..knowledge.service import Learning
from ..links.addresses import understand
from ..memory import store as memory
from ..memory.recall import recall
from ..schemas import Id, Message, NewLink, OwnLanguage, Preview, SearchResult, Touched
from .tools import Arguments, Prepared, Result, Tool, Work, cut
from .web import reasons_for, shown_address

_WITHHELD = "\n[{} more would fit, but only models on this computer may read them. Tell the user if it matters.]"


class Query(Arguments):
    query: Annotated[str, Field(min_length=1, max_length=300, description="What to look for, in a few words")]


class ConversationPart(Arguments):
    id: Id
    before: Annotated[
        Id | None, Field(description="Only what was said before this message. null means the end of the conversation")
    ] = None


class SourceToAdd(Arguments):
    address: Annotated[str, Field(min_length=4, max_length=2000)]
    spoken: Annotated[
        OwnLanguage | None, Field(description="The language that is spoken in a video, if you know it")
    ] = None
    study: Annotated[
        bool, Field(description="Whether a model also picks out what is worth learning, for the user to approve")
    ] = True


def knowing_tools(database: Database, learning: Learning) -> list[Tool[Any]]:
    async def search_library(work: Work, wanted: Query) -> Prepared:
        async def act() -> Result:
            near = await learning.near(wanted.query)

            def look(db: Connection) -> tuple[str, int, list[str]]:
                text, withheld = material.look_further(
                    db, work.answer_id, wanted.query, work.model, work.numbers, near
                )
                return text, withheld, sources.unread(db, private=work.model.local)

            text, withheld, unread = await database.run(look)
            if not text:
                text = "The library says nothing about this."
                if unread:
                    text += f"\n[Not read yet, or not readable: {', '.join(unread[:10])}]"
            note = _WITHHELD.format(withheld) if withheld else ""
            return Result(cut(text, work.room) + note, material=True, recalled=True)

        return Prepared(act, "look")

    async def search_memory(work: Work, wanted: Query) -> Prepared:
        def look(db: Connection) -> tuple[list[memory.Kept], int]:
            fitting = [item.kept for item in recall(memory.active(db), wanted.query)]
            allowed = [kept for kept in fitting if work.model.local or not kept.local_only]
            there = {
                row[0]
                for row in db.execute(
                    "SELECT memory_id FROM message_memories WHERE message_id = ?", (work.answer_id,)
                )
            }
            memory.mark_used(db, work.answer_id, [kept.id for kept in allowed if kept.id not in there], found=True)
            return allowed, len(fitting) - len(allowed)

        async def act() -> Result:
            found, withheld = await database.run(look)
            text = "\n".join(f"- {' '.join(kept.text.split())}" for kept in found) or "Nothing is noted about this."
            note = _WITHHELD.format(withheld) if withheld else ""
            return Result(cut(text, work.room) + note, material=True, recalled=True)

        return Prepared(act, "look")

    def provider(work: Work) -> str | None:
        return None if work.model.local else work.model.provider

    async def search_conversations(work: Work, wanted: Query) -> Prepared:
        async def act() -> Result:
            found = await database.run(
                partial(store.look_back, question=wanted.query, besides=work.conversation_id, provider=provider(work))
            )
            if not found:
                return Result("Nothing was found in earlier conversations.")
            return Result(
                cut("\n\n".join(map(_hit, found)), work.room),
                touched=[_conversation(hit.conversation.id, hit.conversation.title) for hit in found],
                material=True,
            )

        return Prepared(act, "look")

    async def read_conversation(work: Work, wanted: ConversationPart) -> Prepared:
        def look(db: Connection) -> tuple[str, list[Message]]:
            if not store.may_be_read(db, wanted.id, provider=provider(work)):
                raise AppError(404, ErrorCode.NOT_FOUND, "There is no such conversation that you may read.")
            found = store.conversation(db, wanted.id)
            return found.title, found.messages

        async def act() -> Result:
            title, messages = await database.run(look)
            ids = [message.id for message in messages]
            if wanted.before in ids:
                messages = messages[: ids.index(wanted.before)]
            parts: list[str] = []
            room, previous = work.room, ""
            for message in reversed(messages):
                part = f"{'User' if message.role == 'user' else 'You'}: {message.content}"
                room -= len(part) + 2
                if room < 0 and parts:
                    parts.append(f'[There is more before this. To read it, set "before" to {previous}.]')
                    break
                parts.append(cut(part, work.room))
                previous = message.id
            text = f'Conversation "{title}"\n\n' + "\n\n".join(reversed(parts))
            return Result(text, touched=[_conversation(wanted.id, title)], material=True)

        return Prepared(act, "look")

    async def add_source(work: Work, wanted: SourceToAdd) -> Prepared:
        link = understand(wanted.address)  # Refuses what is no address, or not on the public internet.

        async def act() -> Result:
            new = NewLink(
                address=wanted.address,
                # A model on this computer was chosen for a reason. The others know the address already.
                local_only=work.model.local,
                spoken=wanted.spoken,
                study=wanted.study,
                language=_own_language(work.language),
            )
            try:
                source = await learning.add_link(new, "assistant")
            except AppError as error:
                if error.code is not ErrorCode.SOURCE_KNOWN:
                    raise
                known = await database.run(partial(sources.source, source_id=error.detail))
                state = f"its reading is {known.reading.state}" if known.read_at is None else "it has been read"
                return Result(
                    f'It is in the library already, as "{known.name}": {state}. Use search_library to look into it.',
                    touched=[Touched(kind="source", name=known.name, address=None, id=known.id, change=None)],
                )
            return Result(
                f'"{source.name}" is in the library now and is being read. This takes a while: seconds for a page, '
                "minutes for a video. You cannot see what it says yet. Tell the user that they can follow it in the "
                "Learning Center, and ask you about it as soon as it has been read.",
                touched=[Touched(kind="source", name=source.name, address=None, id=source.id, change="made")],
                checked=True,
            )

        preview = Preview(
            address=shown_address(link.address), paths=[], lines=[], hidden=0, code=None, for_task=False
        )
        reasons = reasons_for(work, wanted.address, count=False)
        return Prepared(act, "make", reasons, "library", preview, leaves=True)

    return [
        Tool(
            name="search_library",
            effect="look",
            arguments=Query,
            description="""Search the user's own library: books, pages, videos and recordings they gave you to learn
            from, and what they explained to you. Some passages may have been given to you already. Use it when those
            are not enough. What it finds has numbers for you to cite.""",
            about=lambda wanted: wanted.query,
            prepare=search_library,
        ),
        Tool(
            name="search_memory",
            effect="look",
            arguments=Query,
            description="""Search the notes about the user and their life. What fits the question was given to you
            already, so use it only when you need to know something else about them.""",
            about=lambda wanted: wanted.query,
            prepare=search_memory,
        ),
        Tool(
            name="search_conversations",
            effect="look",
            arguments=Query,
            description="""Search what the user and you have said in earlier conversations. Use it when they refer to
            something that you talked about before.""",
            about=lambda wanted: wanted.query,
            prepare=search_conversations,
        ),
        Tool(
            name="read_conversation",
            effect="look",
            arguments=ConversationPart,
            description="Read an earlier conversation. Its id comes from search_conversations.",
            about=lambda wanted: wanted.id,
            prepare=read_conversation,
        ),
        Tool(
            name="add_source",
            effect="make",
            arguments=SourceToAdd,
            description="""Put a web page, a YouTube video, a file on the web or a public GitHub repository into the
            user's library, to be read and learned from. Use it when they ask you to learn, remember or keep it. To
            only answer a question about a page, use open_page.""",
            about=lambda wanted: wanted.address,
            prepare=add_source,
        ),
    ]


def _own_language(language: str) -> OwnLanguage:
    return "ru" if language == "ru" else "en" if language == "en" else "uz"


def _conversation(conversation_id: str, title: str) -> Touched:
    return Touched(kind="conversation", name=title, address=None, id=conversation_id, change=None)


def _hit(found: SearchResult) -> str:
    day = written_date(datetime.fromtimestamp(found.conversation.updated_at / 1000).astimezone())
    lines = [f'Conversation "{found.conversation.title}", {day}, id {found.conversation.id}']
    lines += [
        f"- {'The user' if hit.role == 'user' else 'You'}: "
        + shorten("".join(part.text for part in hit.fragments), 400)
        for hit in found.hits
    ]
    return "\n".join(lines)
