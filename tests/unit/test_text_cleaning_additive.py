from app.tools.text_cleaning import clean_text, find_email, find_phone, mask_pii


def test_masks_contact_links_and_name():
    text = "Ali Hassan\nali@mail.com | +20 100 123 4567 | github.com/alih\nPython developer"
    masked = mask_pii(text, "Ali Hassan")
    for secret in ("ali@mail.com", "4567", "github.com", "Ali", "Hassan"):
        assert secret not in masked
    assert "Python developer" in masked


def test_date_ranges_are_not_phone_numbers():
    assert mask_pii("Developer 2019 - 2022", None) == "Developer 2019 - 2022"


def test_finds_email_and_phone():
    assert find_email("Contact sara@example.org") == "sara@example.org"
    assert find_phone("Call 01012345678") == "01012345678"


def test_normalizes_bullets_and_whitespace():
    assert clean_text("•  Python – 3 years\r\n\r\n\r\n\r\nSQL") == "- Python - 3 years\n\nSQL"
