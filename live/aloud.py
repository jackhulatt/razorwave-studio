"""The word list for what viewers write, and a message as it's read out.

It holds back an alert's message, hides a name on a card and in the side panel's thank-yous, and keeps a line
of chat off the side panel. The list itself is Jack's, one word a line in ``data/live/alert-words.txt``, never
in this public repo.
``word`` matches that word and its plural, ``word*`` anything starting with it, ``*word*`` anywhere at all.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

LONGEST_WORD, MOST_WORDS = 60, 1000
LONG = 6                           # letters: a shorter word turns up by chance across two others ("go ok")
# letters from other alphabets and emoji that pass for ours, and numbers or signs used as letters
LOOKS = str.maketrans("аеікморсухѕјԁɡıł" "αειικνορτυχ" "ᴀʙᴄᴅᴇɢʜɪᴊᴋʟᴍɴᴏᴘʀᴛᴜᴠᴡʏᴢ",
                      "aeikmopcyxsjdgil" "aeiiknoptux" "abcdeghijklmnoprtuvwyz")
LOOKS |= {start + i: chr(97 + i) for start in (0x1F150, 0x1F170, 0x1F1E6) for i in range(26)}
LEET = str.maketrans("01345678@$!|9", "oieasgtbasiig")
LEET_L = LEET | str.maketrans("1!|", "lll")


def _plain(text: str) -> str:
    """Small letters, without accents or invisible characters."""
    text = unicodedata.normalize("NFKD", text).casefold().translate(LOOKS)
    return "".join(c for c in text if not unicodedata.combining(c) and unicodedata.category(c) != "Cf")


class Words:
    """The words that hold a message back. Spaces, dots or repeated letters inside one don't hide it, nor do
    numbers on either end."""

    def __init__(self, text: str = ""):
        lines = {" ".join(line.split()).casefold() for line in str(text).splitlines()}
        self.words = sorted(lines - {""})
        if len(self.words) > MOST_WORDS or any(len(w) > LONGEST_WORD for w in self.words):
            raise ValueError(f"The word list holds up to {MOST_WORDS} words of {LONGEST_WORD} letters")
        rules = [r for w in self.words if (r := self._rule(w))]
        self.rule = re.compile("|".join(rules)) if rules else None
        self.found = lru_cache(4096)(self._found)  # the same names are looked at many times a second

    @staticmethod
    def _rule(word: str) -> str | None:
        letters = [c for c in _plain(word) if c.isalnum()]
        if not letters:
            return None
        each = [f"{re.escape(c)}+" for c in letters]
        inside = r"[\W_]*".join(each)
        if len(letters) < LONG or word.startswith("*"):    # spaces only count between single letters
            inside = "(?:" + r"(?:[^\w\s]|_)*".join(each) + "|" + r"[\W_]+".join(each) + ")"
        return (("" if word.startswith("*") else r"(?<![^\W\d_])") + inside
                + ("" if word.endswith("*") else r"(?:e?s)?(?![^\W\d_])"))

    def _found(self, text: str | None) -> bool:
        if self.rule is None or not text:
            return False
        # a name runs its words together: "TheBadger" is two of them
        for plain in {_plain(text), _plain(re.sub(r"(?<=[^\W\d_A-Z])(?=[A-Z])", " ", text))}:
            # a sign that ends a word is punctuation, not a letter
            signs = re.sub(r"[!|$@]+(?=\s|$)", " ", plain)
            if any(self.rule.search(t) for t in {plain, signs.translate(LEET), signs.translate(LEET_L)}):
                return True
        return False


def spoken(text: str | None) -> str | None:
    """A message as it's read out, or None when there's nothing in it to say: no emoji, no long runs of one
    letter, and nothing mostly in an alphabet the voice can't read."""
    text = "".join(" " if unicodedata.category(c) in ("So", "Sk", "Cf", "Cs", "Co", "Cn", "Mn", "Me") else c
                   for c in unicodedata.normalize("NFC", text or ""))
    text = re.sub(r"([^\W\d_])\1{2,}", r"\1\1", text, flags=re.I)
    text = " ".join(re.sub(r"([\W\d_])\1{3,}", r"\1\1\1", text).split())
    letters = [c for c in text if c.isalpha()]
    ours = sum(unicodedata.normalize("NFKD", c)[0].isascii() for c in letters)
    if not any(c.isalnum() for c in text) or ours < len(letters) * .7:
        return None
    return text


def spoken_name(name: str | None, words: Words) -> str:
    """The name as it's said: "Someone" when it's hidden, on the list or can't be read."""
    if not name or name == "Whoever you are" or words.found(name):
        return "Someone"
    return spoken(" ".join(re.sub(r"[_\W]+", " ", name).split())) or "Someone"
