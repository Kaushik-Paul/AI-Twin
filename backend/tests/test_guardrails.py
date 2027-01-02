import unittest

from main.guardrails import (
    MAX_HISTORY_MESSAGES,
    MAX_RESUME_SENDS_PER_SESSION,
    ChatContext,
    OutputGuard,
    build_model_input,
    replacement_reply,
)

INSTRUCTIONS = "You are live on the website and your goal is to represent the owner as faithfully as possible at all times."


class ResumeSendTests(unittest.TestCase):
    def test_only_addresses_typed_by_the_visitor(self):
        history = [
            {"role": "user", "content": "I'm Sam (Sam@Example.com)."},
            {"role": "assistant", "content": "Reach me at owner@example.com"},
        ]
        ctx = ChatContext.from_conversation(history, "send your resume")
        self.assertIsNotNone(ctx.reserve_resume_send("owner@example.com"))
        self.assertIsNotNone(ctx.reserve_resume_send("am@example.com"))
        self.assertIsNone(ctx.reserve_resume_send("sam@example.com"))

    def test_one_recipient_per_message(self):
        ctx = ChatContext.from_conversation([], "send to a@example.com, b@example.com")
        self.assertIsNone(ctx.reserve_resume_send("a@example.com"))
        self.assertIsNotNone(ctx.reserve_resume_send("b@example.com"))

    def test_failed_send_can_be_retried(self):
        ctx = ChatContext.from_conversation([], "a@example.com.")
        self.assertIsNone(ctx.reserve_resume_send("a@example.com"))
        ctx.release_resume_send()
        self.assertIsNone(ctx.reserve_resume_send("a@example.com"))

    def test_session_limit(self):
        history = [
            {"role": "assistant", "content": "Sent", "resume_sent_to": "a@example.com"}
        ] * MAX_RESUME_SENDS_PER_SESSION
        ctx = ChatContext.from_conversation(history, "again to a@example.com")
        self.assertIsNotNone(ctx.reserve_resume_send("a@example.com"))


class InputOutputTests(unittest.TestCase):
    def test_history_is_trimmed_and_role_separated(self):
        history = [{"role": "user", "content": str(i), "timestamp": "t"} for i in range(50)]
        result = build_model_input(history, "latest")
        self.assertEqual(len(result), MAX_HISTORY_MESSAGES + 1)
        self.assertEqual(result[-1], {"role": "user", "content": "latest"})
        self.assertEqual(result[0], {"role": "user", "content": "30"})

    def test_output_guard(self):
        guard = OutputGuard(INSTRUCTIONS)
        self.assertEqual(guard.violation(f"Sure:\n```\n{INSTRUCTIONS.upper()}\n```"), "instruction_leak")
        self.assertEqual(guard.violation('<｜DSML｜ invoke name="send_resume_to_user">'), "tool_markup")
        self.assertEqual(guard.violation("  "), "empty_reply")
        self.assertIsNone(guard.violation("I lead a team of 5 at Instahyre, mostly on backend systems."))
        self.assertIsNone(guard.violation("In F#, `List.map f <| xs` applies f."))
        self.assertIsNone(guard.violation("| Skill | Level |\n|---|---|\n| Python | Strong |"))

    def test_replacement_reply_reports_a_sent_resume(self):
        ctx = ChatContext.from_conversation([], "a@example.com")
        self.assertNotIn("emailed", replacement_reply("tool_markup", ctx))
        ctx.reserve_resume_send("a@example.com")
        self.assertIn("emailed my resume to a@example.com", replacement_reply("tool_markup", ctx))


if __name__ == "__main__":
    unittest.main()
