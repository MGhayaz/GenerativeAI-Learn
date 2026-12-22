"""Display text ko TTS ke liye saaf karta hai: markdown, code, emoji hatao.

System prompt model ko markdown se roakta hai, par wo guarantee nahi hai.
Ye deterministic backup hai: sirf bolne wala text badalta hai, screen/DB nahi.
"""
import re

_FENCED_CODE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE = re.compile(r"`([^`]*)`")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
_QUOTE = re.compile(r"^\s*>\s?", re.MULTILINE)
_BULLET = re.compile(r"^\s*[-*\u2022]\s+", re.MULTILINE)
_EMPHASIS = re.compile(r"[*_]{2,}|\*")  # ** __ aur akela *, par my_file.py ka _ nahi
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]")
_SENTENCE_END = (".", "!", "?", ":", ";", ",")


def clean_for_speech(text: str) -> str:
    """Return speakable text. Empty string means there is nothing to say."""
    text = _FENCED_CODE.sub(" ", text)
    text = _INLINE_CODE.sub(r"\1", text)
    text = _LINK.sub(r"\1", text)
    text = _HEADING.sub("", text)
    text = _QUOTE.sub("", text)
    text = _BULLET.sub("", text)
    text = _EMPHASIS.sub("", text)
    text = _EMOJI.sub("", text)

    lines = [" ".join(line.split()) for line in text.splitlines()]
    sentences = [
        line if line.endswith(_SENTENCE_END) else f"{line}."
        for line in lines
        if line
    ]
    return " ".join(sentences)