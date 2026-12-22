import pytest

from speech.text_cleaner import clean_for_speech


def test_markdown_list_becomes_plain_sentences():
    text = (
        "I have created the file.\n"
        "- **File created:** `/restaurant`\n"
        "- **Content:** `hello`"
    )
    assert clean_for_speech(text) == (
        "I have created the file. File created: /restaurant. Content: hello."
    )


def test_plain_text_is_unchanged():
    assert clean_for_speech("Done. The file is ready.") == "Done. The file is ready."


def test_headings_quotes_and_links_are_flattened():
    text = "# Summary\n> noted\nSee [the docs](https://example.com) now"
    assert clean_for_speech(text) == "Summary. noted. See the docs now."


def test_code_blocks_are_not_read_aloud():
    text = "Here is the code:\n```python\nprint('hi')\n```\nAll done."
    assert clean_for_speech(text) == "Here is the code: All done."


def test_emoji_are_removed():
    assert clean_for_speech("Deleted \u2705 the folder \U0001F389") == "Deleted the folder."


def test_underscores_in_file_names_survive():
    assert clean_for_speech("Wrote my_file.py") == "Wrote my_file.py."


@pytest.mark.parametrize("text", ["", "   ", "```code only```", "\U0001F389"])
def test_nothing_speakable_returns_empty(text):
    assert clean_for_speech(text) == ""
    