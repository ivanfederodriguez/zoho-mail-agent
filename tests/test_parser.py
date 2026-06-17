from zoho_mail_watcher.parser import parse_message_candidate, parse_message_candidates


def test_parse_message_candidate_handles_realistic_zoho_row() -> None:
    row = """
    unread
    Alice Example
    Quarterly update
    Revenue grew 18% and the draft is ready for review
    Hoy
    """

    message = parse_message_candidate(row, link="https://mail.zoho.com/zm/#mail/123")

    assert message is not None
    assert message.sender == "Alice Example"
    assert message.subject == "Quarterly update"
    assert message.snippet == "Revenue grew 18% and the draft is ready for review"
    assert message.date == "Hoy"
    assert message.link == "https://mail.zoho.com/zm/#mail/123"


def test_parse_message_candidate_detects_three_line_date() -> None:
    row = """
    Bob
    Server alerts
    10:31 AM
    """

    message = parse_message_candidate(row)

    assert message is not None
    assert message.sender == "Bob"
    assert message.subject == "Server alerts"
    assert message.date == "10:31 AM"
    assert message.snippet == ""


def test_parse_message_candidates_deduplicates_same_row() -> None:
    row = """
    Carol
    Follow up
    Shared docs attached
    Ayer
    """

    messages = parse_message_candidates([(row, "https://mail.zoho.com/1"), (row, "https://mail.zoho.com/1")])

    assert len(messages) == 1
