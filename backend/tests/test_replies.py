import unittest
from types import SimpleNamespace as NS
from unittest import mock

from main import replies
from main.guardrails import ChatContext, OutputGuard

GUARD = OutputGuard("You are live on the website and must represent the owner as faithfully as possible always.")


def turn(*pieces, tool=None):
    events = [NS(type="response.created")]
    events += [NS(type="response.output_text.delta", delta=piece) for piece in pieces]
    if tool:
        item = NS(type="function_call", name=tool)
        events.append(NS(type="response.output_item.added", item=item))
    return events


class FakeRun:
    def __init__(self, events, final_output):
        self.events, self.final_output, self.cancelled = events, final_output, False

    async def stream_events(self):
        for event in self.events:
            if self.cancelled:
                return
            yield NS(type="raw_response_event", data=event)

    def cancel(self):
        self.cancelled = True


class StreamingReplyTests(unittest.IsolatedAsyncioTestCase):
    async def reply(self, *runs, context=None):
        sent = []

        async def emit(event):
            sent.append(event)

        with mock.patch.object(replies.Runner, "run_streamed", side_effect=runs):
            final = await replies.generate_reply([], context or ChatContext(), GUARD, emit, "s")
        return final, sent

    async def test_releases_whole_sentences(self):
        final, sent = await self.reply(
            FakeRun(turn("I work", " in Noida. I lead", " a team"), "I work in Noida. I lead a team")
        )
        self.assertEqual(sent, [{"type": "delta", "text": "I work in Noida. "}])
        self.assertEqual(final, "I work in Noida. I lead a team")

    async def test_false_claim_is_never_shown(self):
        final, sent = await self.reply(
            FakeRun(turn("Sure. ", "I've sent my resume to you. ", "Bye."), "unused"),
            FakeRun(turn("What address should I use?"), "What address should I use?"),
        )
        self.assertNotIn("I've sent", str(sent))
        self.assertIn({"type": "replace", "text": ""}, sent)
        self.assertEqual(final, "What address should I use?")

    async def test_text_before_a_tool_call_is_withdrawn(self):
        final, sent = await self.reply(
            FakeRun(
                turn("Let me look. ", tool="get_github_projects") + turn("Here they are.\n", "- One"),
                "Here they are.\n- One",
            )
        )
        self.assertEqual([event["type"] for event in sent], ["delta", "status", "replace", "delta"])
        self.assertEqual(final, "Here they are.\n- One")


if __name__ == "__main__":
    unittest.main()
