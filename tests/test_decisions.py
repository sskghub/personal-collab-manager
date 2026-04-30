import unittest

from src.classify import classify_email
from src.decide import decide_action
from src.time_rules import is_off_hours


class DecisionRuleTests(unittest.TestCase):
    def test_spam_is_ignored(self):
        email = {
            "subject": "Dear Influencer",
            "body": "Dear Influencer, join our creator network for exposure.",
            "received_hour": 12,
        }
        category, _ = classify_email(email)
        decision = decide_action(email, category)
        self.assertEqual(category, "spam_or_irrelevant")
        self.assertEqual(decision["action"], "ignore")

    def test_pricing_request_is_flagged(self):
        email = {
            "subject": "Collaboration pricing",
            "body": "Can you send your rate card and audience insights?",
            "received_hour": 10,
        }
        category, _ = classify_email(email)
        decision = decide_action(email, category)
        self.assertEqual(category, "pricing_question")
        self.assertEqual(decision["action"], "flag_for_review")

    def test_daytime_paid_collab_goes_to_review(self):
        email = {
            "subject": "Paid collaboration",
            "body": "We want a paid collaboration for our AI tool launch campaign this month.",
            "received_hour": 14,
        }
        category, _ = classify_email(email)
        decision = decide_action(email, category)
        self.assertEqual(category, "paid_collab")
        self.assertEqual(decision["action"], "send_to_review")

    def test_off_hours_paid_collab_can_auto_reply(self):
        email = {
            "subject": "Paid collaboration",
            "body": "We want a paid collaboration for our AI tool launch campaign this month.",
            "received_hour": 23,
        }
        category, _ = classify_email(email)
        decision = decide_action(email, category)
        self.assertEqual(category, "paid_collab")
        self.assertEqual(decision["action"], "auto_reply")

    def test_stale_thread_gets_follow_up(self):
        email = {
            "subject": "Re: campaign",
            "body": "Following up on the campaign.",
            "received_hour": 11,
            "we_spoke_last": True,
            "last_outbound_days_ago": 4,
        }
        category, _ = classify_email(email)
        decision = decide_action(email, category)
        self.assertEqual(category, "follow_up_needed")
        self.assertEqual(decision["action"], "send_follow_up")

    def test_unclear_collab_is_flagged(self):
        email = {
            "subject": "Collab?",
            "body": "Hi, we want to collaborate.",
            "received_hour": 13,
        }
        category, _ = classify_email(email)
        decision = decide_action(email, category)
        self.assertEqual(category, "unclear")
        self.assertEqual(decision["action"], "flag_for_review")

    def test_off_hours_window(self):
        self.assertTrue(is_off_hours(23))
        self.assertTrue(is_off_hours(2))
        self.assertFalse(is_off_hours(14))


if __name__ == "__main__":
    unittest.main()
