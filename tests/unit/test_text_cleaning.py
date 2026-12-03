from app.tools.text_cleaning import clean_text, find_email, find_phone, mask_pii


def test_masks_email_phone_link_and_name():
    text = "Ali Hassan\nali@mail.com | +20 100 123 4567 | github.com/alih\nPython developer"
    masked = mask_pii(text, "Ali Hassan")
    assert "ali@mail.com" not in masked
    assert "4567" not in masked
    assert "github.com" not in masked
    assert "Ali" not in masked and "Hassan" not in masked
    assert "Python developer" in masked


def test_date_ranges_are_not_masked_as_phones():
    assert mask_pii("Developer 2019 - 2022", None) == "Developer 2019 - 2022"


def test_find_email_and_phone():
    text = "Contact: sara@example.org, 01012345678"
    assert find_email(text) == "sara@example.org"
    assert find_phone(text) == "01012345678"


def test_clean_text_normalizes_bullets_and_spaces():
    assert clean_text("\u2022  Python \u2013 3 years\r\n\r\n\r\n\r\nSQL") == "- Python - 3 years\n\nSQL"
