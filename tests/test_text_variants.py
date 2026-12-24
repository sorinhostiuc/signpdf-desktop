from src.core.text_variants import format_text_variants, parse_text_variants


def test_parse_text_variants_keeps_quoted_multiline_entry():
    text = 'case-a\n"Alpha Header\nBeta Label"\ncase-b'

    assert parse_text_variants(text) == [
        "case-a",
        "Alpha Header\nBeta Label",
        "case-b",
    ]


def test_format_text_variants_round_trips_multiline_entry():
    variants = ["case-a", "Alpha Header\nBeta Label"]

    formatted = format_text_variants(variants)

    assert formatted == 'case-a\n"Alpha Header\nBeta Label"'
    assert parse_text_variants(formatted) == variants
