from app.masking import mask_id, mask_ids, scrub


def test_mask_id_keeps_last_four() -> None:
    assert mask_id("1234 5678 9012") == "xxxx9012"
    assert mask_id("ABCDE1234F") == "xxxx234F"
    assert mask_id("123") == "xxxx"


def test_mask_ids_dedupes_and_skips_blanks() -> None:
    assert mask_ids(["1234-5678-9012", "123456789012", " "]) == "xxxx9012"


def test_scrub_masks_reported_ids_and_stray_long_numbers() -> None:
    assert scrub("PAN ABCDE1234F", ["ABCDE1234F"]) == "PAN xxxx234F"
    assert scrub("Aadhaar 1234 5678 9012", []) == "Aadhaar xxxx9012"
    assert scrub("SBI a/c 00123456789012", []) == "SBI a/c xxxx9012"


def test_scrub_leaves_dates_and_short_numbers() -> None:
    for text in ("Tax return FY 2024-25", "Due 15/03/2027", "Policy 2024-2030", "Ward 12"):
        assert scrub(text, []) == text


def test_summary_scrub_keeps_phone_numbers_but_masks_known_ids() -> None:
    text = "Policy 123456789. Agent 98100 12345."
    assert scrub(text, ["123456789"], stray=False) == "Policy xxxx6789. Agent 98100 12345."
