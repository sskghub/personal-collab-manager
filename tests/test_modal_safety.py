from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
MODAL_APP = (ROOT / "modal_app.py").read_text()


class ModalSafetyTests(unittest.TestCase):
    def test_email_send_guard_exists(self):
        self.assertIn("def email_send_enabled", MODAL_APP)
        self.assertIn("ENABLE_EMAIL_SEND", MODAL_APP)
        self.assertIn("EMAIL_SEND_DISABLED", MODAL_APP)

    def test_private_config_is_not_hardcoded(self):
        forbidden = [
            "GMAIL_REFRESH_TOKEN =",
            "GMAIL_CLIENT_SECRET =",
            "TELEGRAM_BOT_TOKEN =",
            "TELEGRAM_CHAT_ID =",
            "SHEET_ID = \"",
        ]
        for token in forbidden:
            self.assertNotIn(token, MODAL_APP)

    def test_public_secret_name_is_generic(self):
        self.assertIn("personal-collab-manager-env", MODAL_APP)
        self.assertIn("MODAL_SECRET_NAME", MODAL_APP)

    def test_no_public_rate_amounts_are_hardcoded(self):
        self.assertNotIn("$", MODAL_APP)
        self.assertIn("PRICING_TABLE", MODAL_APP)
        self.assertIn("No public rates are configured", MODAL_APP)


if __name__ == "__main__":
    unittest.main()
