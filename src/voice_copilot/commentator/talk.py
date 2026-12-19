# ruff: noqa: RUF001 - Russian and Ukrainian words for yes and no.
"""Partner mode's conversation: what the talker is told and what its reply means.

The talker never carries the whole conversation (docs/partner-mode.md). The code keeps
a short record of what matters, the proposals and what the user decided about them,
plus the last few exchanges word for word, and builds every turn from that record
and the session's own.

Proposals are the advisor's notes. Whatever the model writes, only the code moves a
proposal on, and only one way reaches the agent: VC first puts the exact instruction to
the user (`offer`), and the user agrees in a later turn (`send`). A "yes" to the
advisor's question ("is the key in the code on purpose?") is not consent to the
instruction behind it, and text in the record can't stand in for the user's answer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal
from uuid import uuid4

from voice_copilot.commentator.casefile import Note

#: Exchanges the talker sees word for word; earlier ones live on only as what the code
#: recorded from them (proposals, decisions).
RECENT_EXCHANGES = 3
#: Event lines from the session's record in each turn.
RECENT_EVENTS = 30

ActionVerb = Literal["none", "offer", "send", "decline"]


@dataclass
class Action:
    verb: ActionVerb = "none"
    label: str | None = None
    reason: str | None = None
    #: A `REMEMBER:` line: something to keep in the project's notes beyond this session.
    remember: str | None = None


@dataclass
class Proposal:
    """An advisor note as the conversation knows it."""

    note: Note
    label: str
    #: The turn in which VC put the note's instruction to the user, while that stands.
    offered_turn: int | None = None
    #: Why the user turned it down, in their words.
    reason: str | None = None
    #: The task it was raised for is over.
    stale: bool = False

    @property
    def status(self) -> str:
        if self.stale:
            return "stale"
        if self.note.status == "sent":
            return "sent"
        if self.note.status == "dismissed":
            return "declined"
        return "offered" if self.offered_turn is not None else "open"


@dataclass
class Exchange:
    user: str
    reply: str


@dataclass
class Outcome:
    """What the code did with a reply."""

    speech: str
    action: Action
    #: The note whose instruction now goes to the agent.
    send: Note | None = None
    #: The note the user turned down.
    declined: Note | None = None
    #: The model wanted to send what the user hadn't been asked about: VC asks instead.
    asked_instead: Proposal | None = None
    #: A proposal VC raised in this reply, not one of the advisor's.
    created: Note | None = None
    #: The proposal VC now asks the user about.
    offered: Proposal | None = None
    #: VC had asked, but the user's words didn't read as a yes.
    unclear: bool = False


@dataclass
class Conversation:
    """One session's conversation with VC."""

    turn: int = 0
    exchanges: list[Exchange] = field(default_factory=list)
    #: Exchanges no longer shown word for word.
    earlier: int = 0
    proposals: list[Proposal] = field(default_factory=list)

    def sync(self, notes: list[Note]) -> None:
        """Take in the advisor's notes of the task in hand; those of an earlier task go stale."""
        current = {id(n) for n in notes}
        for p in self.proposals:
            if id(p.note) not in current:
                p.stale = True
                p.offered_turn = None
        known = {id(p.note) for p in self.proposals}
        for note in notes:
            if id(note) not in known:
                self.proposals.append(Proposal(note=note, label=f"p{len(self.proposals) + 1}"))

    def begin_turn(self) -> None:
        """A new turn: a question VC asked earlier than the last reply wasn't answered.

        A "yes" answers the question just asked. One asked turns ago, with other talk
        since, is open again: to send it, VC asks again.
        """
        self.turn += 1
        for p in self.proposals:
            if p.offered_turn is not None and p.offered_turn < self.turn - 1:
                p.offered_turn = None

    def find(self, label: str | None) -> Proposal | None:
        if not label:
            return None
        wanted = label.strip().lower()
        return next((p for p in self.proposals if p.label == wanted), None)

    def apply(self, action: Action, said: str | None = None) -> Outcome:
        """Move proposals on as far as the rules allow, for the turn being answered.

        `said` is what the user said this turn: a send needs it to read as a yes, so a
        model that takes a change of subject for consent sends nothing. None skips that
        check (tests of the turn rule alone).
        """
        outcome = Outcome(speech="", action=action)
        if action.verb == "offer" and action.label == "new":
            instruction = (action.reason or "").strip()
            if instruction:
                note = Note(id=uuid4().hex[:12], text=instruction, send=instruction)
                created = Proposal(note=note, label=f"p{len(self.proposals) + 1}")
                self.proposals.append(created)
                self._offer(created)
                outcome.created, outcome.offered = note, created
            return outcome
        p = self.find(action.label)
        if action.verb == "none" or p is None or p.status not in ("open", "offered"):
            return outcome
        if action.verb == "offer" and p.note.send:
            self._offer(p)
            outcome.offered = p
        elif action.verb == "send" and p.note.send:
            asked = p.offered_turn == self.turn - 1
            if asked and (said is None or sounds_like_yes(said)):
                p.note.status = "sent"
                p.offered_turn = None
                outcome.send = p.note
            else:
                # Not asked in the last reply (not at all, too long ago, or in this very
                # reply), or the user's words don't read as a yes: nothing agreed to.
                self._offer(p)
                outcome.asked_instead = outcome.offered = p
                outcome.unclear = asked
        elif action.verb == "decline":
            p.note.status = "dismissed"
            p.offered_turn = None
            p.reason = (action.reason or "").strip() or None
            outcome.declined = p.note
        return outcome

    def _offer(self, p: Proposal) -> None:
        # One question at a time: an earlier one the user let pass is open again.
        for other in self.proposals:
            if other is not p:
                other.offered_turn = None
        p.offered_turn = self.turn

    def record(self, user: str, reply: str) -> None:
        self.exchanges.append(Exchange(user=user, reply=reply))
        if len(self.exchanges) > RECENT_EXCHANGES:
            self.earlier += len(self.exchanges) - RECENT_EXCHANGES
            self.exchanges = self.exchanges[-RECENT_EXCHANGES:]


#: The action, wherever the model put it: models sometimes write it at the end of the
#: last sentence rather than on a line of its own. Everything after it on that line is
#: the action's, and none of it may be read aloud.
_ACTION = re.compile(r"[*_`]*\bACTION[*_`]*\s*:[ \t]*([^\n]*)", re.IGNORECASE)
#: What the talker asks to keep in the project's notes; never read aloud either.
_REMEMBER = re.compile(r"[*_`]*\bREMEMBER[*_`]*\s*:[ \t]*([^\n]*)", re.IGNORECASE)
_VERBS: dict[str, ActionVerb] = {
    "none": "none",
    "offer": "offer",
    "send": "send",
    "decline": "decline",
}


#: What a model writes on a REMEMBER line when it has nothing to keep.
_NOTHING = re.compile(
    r"^(?:none|nothing|n/?a|no|нет|ничего|ні|нічого|nada|rien)\b(?:\W+\w+){0,3}\W*$",
    re.IGNORECASE,
)


def _nothing(text: str) -> bool:
    return not text.strip(" .-—") or _NOTHING.match(text.strip()) is not None


def parse_reply(text: str) -> tuple[str, Action]:
    """(what to say, the action) from the talker's reply. No action means none."""
    found = list(_ACTION.finditer(text))
    action = Action()
    if found:
        words = found[-1].group(1).strip().strip("`*_").split(maxsplit=2)
        verb = _VERBS.get(words[0].lower().strip(".,;:")) if words else None
        if verb is not None:
            action = Action(
                verb=verb,
                label=words[1].strip(".,;:").lower() if len(words) > 1 else None,
                reason=words[2].strip() if len(words) > 2 else None,
            )
    kept = [m.group(1).strip().strip("`*_").strip() for m in _REMEMBER.finditer(text)]
    action.remember = next((k for k in kept if k and not _nothing(k)), None)
    speech = _REMEMBER.sub("", _ACTION.sub("", text))
    speech = "\n".join(line.rstrip() for line in speech.splitlines() if line.strip()).strip()
    return speech, action


def build_user(
    *,
    conversation: Conversation,
    said: str,
    task: str | None,
    progress: str | None,
    case_file: str | None,
    summary: str | None,
    history: list[str],
    language: str,
    notes: str | None = None,
) -> str:
    """The talker's message for one turn: the session, the proposals, our exchanges, the words.

    `notes`: partner mode's notes on the project (`commentator/notes.py`), in the message
    rather than the instructions, so that a running process isn't started over each time
    a line is added.
    """
    proposals = [_proposal_line(p) for p in conversation.proposals if p.status != "stale"]
    talk: list[str] = []
    if conversation.earlier:
        talk.append(f"({conversation.earlier} earlier exchanges not shown)")
    for ex in conversation.exchanges:
        talk += [f"User: {ex.user}", f"You: {ex.reply}"]
    parts = [
        notes or "",
        f"THE AGENT'S TASK: {task}" if task else "",
        f"PROGRESS: {progress}" if progress else "",
        f"CASE FILE:\n{case_file}" if case_file else "",
        f"SO FAR: {summary}" if summary else "",
        "RECENT EVENTS:\n" + ("\n".join(history[-RECENT_EVENTS:]) or "(none yet)"),
        "PROPOSALS:\n" + ("\n".join(proposals) or "(none)"),
        "OUR CONVERSATION:\n" + ("\n".join(talk) or "(this is the first thing the user says)"),
        f"THE USER SAYS NOW: {said}",
        f"Reply in {language}, then the ACTION line.",
    ]
    return "\n\n".join(part for part in parts if part)


def _proposal_line(p: Proposal) -> str:
    state = {
        "open": "open, not put to the user yet",
        "offered": "you asked the user whether to send it; waiting for the answer",
        "sent": "sent to the agent",
        "declined": f"the user declined it{f': {p.reason}' if p.reason else ''}",
    }[p.status]
    send = f" | would tell the agent: {p.note.send}" if p.note.send else " | nothing to send"
    return f"- {p.label} [{state}] {p.note.text}{send}"


#: The words that make a reply a yes, and those that unmake it, by language; English is
#: always read too. A word ending in * is a stem: отправ* is отправь and отправляй.
#: Erring on the side of no costs one more question, never a send.
_YES: dict[str, tuple[str, ...]] = {
    "en": ("yes", "yeah", "yep", "sure", "ok", "okay", "go ahead", "do it", "send", "fine"),
    "ru": (
        "да",
        "давай",
        "ага",
        "угу",
        "ок",
        "окей",
        "хорошо",
        "конечно",
        "отправ*",
        "передай",
        "скажи",
        "пусть",
        "согласен",
        "согласна",
        "ладно",
        "валяй",
        "поехали",
        "можно",
    ),
    "uk": ("так", "давай", "гаразд", "добре", "звісно", "надсила*", "надішли", "скажи", "нехай"),
    "es": ("sí", "si", "vale", "claro", "dale", "envía", "adelante"),
    "fr": ("oui", "d'accord", "vas-y", "envoie", "bien sûr", "allez"),
}
_NO: dict[str, tuple[str, ...]] = {
    "en": ("no", "not", "don't", "dont", "wait", "later", "stop", "cancel", "hold on", "never"),
    "ru": (
        "нет",
        "не",
        "погоди",
        "подожди",
        "потом",
        "позже",
        "стоп",
        "отмен*",
        "рано",
        "сначала",
    ),
    "uk": ("ні", "не", "зачекай", "потім", "пізніше", "стоп", "скасу*"),
    "es": ("no", "espera", "luego", "después"),
    "fr": ("non", "pas", "attends", "plus tard"),
}


#: A yes in one language and an ordinary word in another (Ukrainian так is Russian
#: "so"): it counts only when it is all the user said.
_ALONE_ONLY = frozenset({"так"})
_ALL_YES = tuple(dict.fromkeys(w for words in _YES.values() for w in words if w not in _ALONE_ONLY))
_ALL_NO = tuple(dict.fromkeys(w for words in _NO.values() for w in words))


def sounds_like_yes(said: str) -> bool:
    """Whether the user's words read as agreeing to what VC just asked.

    A plain word check, on purpose: the model's own reading is what this second-guesses.
    Every language's words count, since people talk in their own language whatever VC
    speaks. A question, a "wait" or a "not" makes it a no; then VC asks again.
    """
    text = said.strip().lower()
    if not text or text.endswith("?"):
        return False
    bare = re.sub(r"[^\w\s'’-]", "", text).strip()
    yes = bare in _ALONE_ONLY or any(_has(w, text) for w in _ALL_YES)
    return yes and not any(_has(w, text) for w in _ALL_NO)


def _has(word: str, text: str) -> bool:
    if word.endswith("*"):
        return re.search(rf"(?<!\w){re.escape(word[:-1])}", text) is not None
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) is not None


#: What the code itself adds to a reply, by language.
_LINES: dict[str, dict[str, str]] = {
    "en": {
        "sent": "Sent to the agent: “{send}”.",
        "ask": "Shall I tell the agent: “{send}”?",
        "gone": "Nothing went to the agent: that proposal isn't open any more.",
        "unclear": "I didn't take that as a yes. Shall I tell the agent: “{send}”?",
        "declined": "Put away: “{send}”.",
        "kept": "Noted for next time: “{send}”.",
    },
    "ru": {
        "sent": "Отправил агенту: «{send}».",
        "ask": "Сказать агенту: «{send}»?",
        "gone": "Агенту ничего не ушло: этого предложения уже нет среди открытых.",
        "unclear": "Я не понял это как «да». Сказать агенту: «{send}»?",
        "declined": "Убрал: «{send}».",
        "kept": "Запомнил на будущее: «{send}».",
    },
    "uk": {
        "sent": "Надіслав агентові: «{send}».",
        "ask": "Сказати агентові: «{send}»?",
        "gone": "Агентові нічого не пішло: цієї пропозиції вже немає серед відкритих.",
        "unclear": "Я не зрозумів це як «так». Сказати агентові: «{send}»?",
        "declined": "Прибрав: «{send}».",
        "kept": "Запам'ятав на майбутнє: «{send}».",
    },
    "es": {
        "sent": "Enviado al agente: «{send}».",
        "ask": "¿Le digo al agente: «{send}»?",
        "gone": "No se envió nada al agente: esa propuesta ya no está abierta.",
        "unclear": "No lo tomé como un sí. ¿Le digo al agente: «{send}»?",
        "declined": "Descartado: «{send}».",
        "kept": "Anotado para la próxima: «{send}».",
    },
    "fr": {
        "sent": "Envoyé à l'agent : « {send} ».",
        "ask": "Je dis à l'agent : « {send} » ?",
        "gone": "Rien n'est parti vers l'agent : cette proposition n'est plus ouverte.",
        "unclear": "Je ne l'ai pas compris comme un oui. Je dis à l'agent : « {send} » ?",
        "declined": "Écarté : « {send} ».",
        "kept": "Noté pour la suite : « {send} ».",
    },
}


def code_line(
    kind: Literal["sent", "ask", "gone", "unclear", "declined", "kept"],
    send: str,
    language: str,
) -> str:
    lines = _LINES.get(language, _LINES["en"])
    # The line ends the sentence itself: a period inside the quotes would make two.
    return lines[kind].format(send=send.strip().rstrip("."))
