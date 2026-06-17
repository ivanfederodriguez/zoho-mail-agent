from zoho_mail_watcher.db import MessageStore
from zoho_mail_watcher.models import MailMessage


def test_message_store_saves_without_duplicates(tmp_path) -> None:
    store = MessageStore(tmp_path / "state.sqlite")
    message = MailMessage.from_parts(
        sender="Alice",
        subject="Hello",
        date="Today",
        snippet="Short preview",
        link="https://mail.zoho.com/",
    )

    assert store.save_messages([message], notified=False) == 1
    assert store.save_messages([message], notified=False) == 0

    assert store.count_messages() == 1
    assert message.fingerprint in store.load_seen_fingerprints()
    assert store.get_message(message.fingerprint) == message
