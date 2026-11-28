from cew.layout import Line, drop_title_block, group_lines, group_paragraphs, is_page_number, join_lines, split_columns


def word(text, x0, top):
    return {"text": text, "x0": x0, "top": top}


def test_is_page_number():
    assert is_page_number(word("3", 302, 699), 3)
    assert not is_page_number(word("3", 302, 699), 4)
    assert not is_page_number(word("25", 276, 620), 25)


def test_drop_title_block_keeps_heading_and_below():
    words = [word("junk", 72, 80), word("EXPANSIONS,", 72, 178), word("7", 72, 220)]
    assert [w["text"] for w in drop_title_block(words)] == ["EXPANSIONS,", "7"]


def test_split_columns():
    left, right = split_columns([word("a", 72, 10), word("b", 324, 10)])
    assert [w["text"] for w in left] == ["a"]
    assert [w["text"] for w in right] == ["b"]


def test_group_lines_orders_words_left_to_right():
    lines = group_lines([word("world", 120, 101), word("hello", 72, 100), word("next", 72, 114)])
    assert lines == [Line(100, "hello world"), Line(114, "next")]


def test_group_paragraphs_splits_on_large_gaps():
    lines = [Line(100, "one"), Line(114, "two"), Line(150, "three")]
    assert group_paragraphs(lines) == ["one two", "three"]


def test_join_lines_keeps_real_hyphens():
    assert join_lines(["HART-", "LYMAN COS."]) == "HART-LYMAN COS."
    assert join_lines(["a  b", " c"]) == "a b c"
