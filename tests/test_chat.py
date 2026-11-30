"""The chat session without any AI: what the page is sent while an answer streams, retry/rewind, saving, export.
Run: python -m unittest discover -s tests"""
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hanpaper"))
import chat  # noqa: E402
import llm  # noqa: E402
import papers  # noqa: E402


class FakePaper:
    id = "testpaper0001"

    def __init__(self):
        self.dir = tempfile.mkdtemp()

    def f(self, *names):
        return os.path.join(self.dir, *names)

    def doc(self):
        return {"units": [{"id": "u1", "kind": "para", "page": 2, "text": "Some text."}]}

    def glossary(self):
        return {"field": "", "terms": []}

    def meta(self):
        return {"title": "Test Paper"}


def fake_stream(pieces, gate=None):
    def stream(system, msgs, role, effort, web, stop):
        fake_stream.last_msgs = msgs
        for p in pieces:
            if gate:
                gate.wait(5)
            if stop.is_set():
                return
            yield p
    return stream


class ChatTest(unittest.TestCase):
    def setUp(self):
        self._stream = llm.stream
        self.c = chat.Chat(FakePaper())

    def tearDown(self):
        llm.stream = self._stream

    def wait_done(self):
        for _ in range(200):
            if not self.c.running:
                return
            time.sleep(0.01)
        self.fail("answer did not finish")

    def test_answer_and_incremental_updates(self):
        llm.stream = fake_stream(["안녕", "하세요 [¶u1]"])
        self.assertTrue(self.c.send("질문"))
        self.wait_done()
        full = self.c.since(0, 0, 0)
        self.assertEqual([m["role"] for m in full["items"]], ["user", "assistant"])
        self.assertEqual(full["items"][1]["text"], "안녕하세요 [¶u1]")
        # a client that already has both items gets only the last one
        tail = self.c.since(full["rev"] - 1, full["gen"], 2)
        self.assertIn("last", tail)
        self.assertEqual(self.c.since(full["rev"], full["gen"], 2)["same"], True)

    def test_retry_and_rewind(self):
        llm.stream = fake_stream(["첫 답"])
        self.c.send("질문")
        self.wait_done()
        llm.stream = fake_stream(["둘째 답"])
        self.assertTrue(self.c.retry())
        self.wait_done()
        items = self.c.snapshot()["items"]
        self.assertEqual([m["text"] for m in items], ["질문", "둘째 답"])
        r = self.c.rewind()
        self.assertEqual(r["text"], "질문")
        self.assertEqual(self.c.snapshot()["items"], [])

    def test_saved_while_streaming(self):
        gate = threading.Event()
        llm.stream = fake_stream(["부분", " 답"], gate)
        self.c.send("질문")
        saved = papers.jload(self.c.p.f("chat.json"), [])
        self.assertEqual(saved[0]["text"], "질문")           # the question is on disk before any answer
        gate.set()
        self.wait_done()
        saved = papers.jload(self.c.p.f("chat.json"), [])
        self.assertEqual(saved[1]["text"], "부분 답")

    def test_long_history_is_trimmed_with_a_note(self):
        self.c.items = [{"role": r, "text": f"m{i}"} for i in range(30) for r in ("user", "assistant")]
        llm.stream = fake_stream(["답"])
        self.c.send("새 질문")
        self.wait_done()
        self.assertLessEqual(len(fake_stream.last_msgs), chat.HISTORY)
        self.assertEqual(fake_stream.last_msgs[0]["role"], "user")
        self.assertIn("note", self.c.snapshot()["items"][-1])

    def test_wait_returns_on_change(self):
        rev = self.c.rev
        threading.Timer(0.05, lambda: self.c.clear()).start()
        t = time.time()
        r = self.c.wait(rev, self.c.gen, 0, 5)
        self.assertLess(time.time() - t, 2)
        self.assertNotEqual(r["rev"], rev)

    def test_markdown_export(self):
        llm.stream = fake_stream(["근거 [¶u1]"])
        self.c.send("질문")
        self.wait_done()
        out = self.c.markdown()
        self.assertIn("# 질문 기록 — Test Paper", out)
        self.assertIn("근거 (¶3쪽)", out)


if __name__ == "__main__":
    unittest.main()
