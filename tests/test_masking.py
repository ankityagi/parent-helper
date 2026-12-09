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


def test_sensitive_fact_text_keeps_only_last_4_of_each_id() -> None:
    from app.masking import mask_sensitive_text

    assert mask_sensitive_text("ABCDE1234F") == "xxxx234F"
    assert mask_sensitive_text("Aadhaar 1234 5678 9012") == "Aadhaar xxxx9012"
    assert mask_sensitive_text("a/c 30123456789 IFSC SBIN0001234") == "a/c xxxx6789 IFSC xxxx1234"
    assert mask_sensitive_text("card 5012 3456 7890 1234 exp 2027-03-01") == (
        "card xxxx1234 exp 2027-03-01"
    )
    assert mask_sensitive_text("Locker 42 at SBI Sector 15") == "Locker 42 at SBI Sector 15"


def test_ids_and_secrets_are_recognised_in_code() -> None:
    from app.masking import is_secret, looks_like_id

    assert looks_like_id("PAN", "x")
    assert looks_like_id("Papa's number", "ABCDE1234F")
    assert not looks_like_id("Family doctor", "Dr Mehta 98100 12345")
    assert is_secret("ATM PIN", "4321")
    assert is_secret("netbanking", "password is hunter2")
    assert not is_secret("Pinned note", "spinach")
