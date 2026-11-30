"""The paper agent: questions about the open paper, answered with the whole paper in context."""
import re
import threading
import time

import llm
import papers
import settings

_sessions = {}
HISTORY = 20            # messages of earlier conversation sent along with a question
SAVE_EVERY = 3.0        # seconds between saves of an answer that is still streaming


class Chat:
    def __init__(self, paper):
        self.p = paper
        self.items = papers.jload(paper.f("chat.json"), [])
        self.running = False
        self.stop = threading.Event()
        self.rev = 1
        self.gen = 1            # bumped when the history is replaced, so a client's item count is only trusted within one generation
        self.lock = threading.Lock()
        self.changed = threading.Condition(self.lock)   # streaming clients wait on this for the next change

    def _bump(self):
        """Call with the lock held after any change."""
        self.rev += 1
        self.changed.notify_all()

    def _save(self):
        with self.lock:
            # an answer cut off by closing the app is kept, marked as cut off
            items = [dict(i, streaming=False, text=i["text"] + "\n\n_(앱이 닫혀 중단됨)_") if i.get("streaming")
                     else dict(i, streaming=False) for i in self.items]
        papers.jsave(self.p.f("chat.json"), items)

    def snapshot(self):
        with self.lock:
            return {"items": [dict(i) for i in self.items], "running": self.running, "rev": self.rev, "gen": self.gen}

    def _since(self, rev, gen, n):
        if rev == self.rev:
            return {"rev": rev, "same": True, "running": self.running}
        # while an answer streams only the last item changes: send just that one instead of the whole history
        if gen == self.gen and n and n == len(self.items):
            return {"rev": self.rev, "gen": self.gen, "running": self.running, "last": dict(self.items[-1])}
        return {"items": [dict(i) for i in self.items], "running": self.running, "rev": self.rev, "gen": self.gen}

    def since(self, rev, gen, n):
        """What a client at (rev, gen, n items) needs: nothing, only the last item, or everything."""
        with self.lock:
            return self._since(rev, gen, n)

    def wait(self, rev, gen, n, timeout):
        """Like since(), but first waits (up to timeout) for something newer than rev."""
        with self.lock:
            self.changed.wait_for(lambda: self.rev != rev, timeout)
            return self._since(rev, gen, n)

    def _paper_text(self):
        d = self.p.doc()
        if not d:
            return "(아직 분석 전)"
        out = []
        for u in d["units"]:
            if u["kind"] in ("running", "figtext", "other") or (u["kind"] == "table" and len(u["text"]) < 3):
                continue
            t = u["text"].strip()
            if not t:
                continue
            out.append(f"[{u['id']}|{u['kind']}|p{u['page'] + 1}] {t}")
        return "\n".join(out)

    def system(self):
        g = self.p.glossary()
        st = settings.get()
        web = ("\n- 관련 연구·최신 동향처럼 논문 밖 정보가 필요하면 웹 검색을 써도 된다. 쓴 출처는 링크로 밝힌다."
               if st.get("web_search") else "")
        return papers.CHAT_SYSTEM.format(field=g.get("field") or "미상", web=web,
                                         glossary="\n".join(f"- {t['en']} → {t['ko']}" for t in g.get("terms", [])[:120]) or "(없음)",
                                         paper=self._paper_text())

    def _begin(self):
        """Append an empty answer and start writing it. Call with the lock held."""
        self.items.append({"role": "assistant", "text": "", "streaming": True, "tools": [], "at": time.time()})
        self._bump()
        self.running = True
        self.stop.clear()
        threading.Thread(target=self._run, daemon=True).start()

    def send(self, text, context=None):
        q = text.strip()
        shown = q
        if context and context.get("text"):
            q = f"[사용자가 선택한 부분 ({', '.join(context.get('units') or [])})]\n«{context['text'][:3000]}»\n\n{q}"
        with self.lock:
            if self.running:
                return False
            self.items.append({"role": "user", "text": shown, "context": (context or {}).get("text", "")[:300] or None,
                               "units": (context or {}).get("units"), "prompt": q, "at": time.time()})
            self._begin()
        self._save()                                   # the question survives even if the app closes mid-answer
        return True

    def _last_user(self):
        return max((i for i, m in enumerate(self.items) if m["role"] == "user"), default=None)

    def retry(self):
        """Answer the last question again."""
        with self.lock:
            i = self._last_user()
            if self.running or i is None:
                return False
            self.items = self.items[:i + 1]
            self.gen += 1
            self._begin()
        self._save()
        return True

    def rewind(self):
        """Take back the last question (and its answer) so it can be edited; returns what it was."""
        with self.lock:
            i = self._last_user()
            if self.running or i is None:
                return None
            u = self.items[i]
            self.items = self.items[:i]
            self.gen += 1
            self._bump()
        self._save()
        return {"text": u["text"], "units": u.get("units")}

    def _run(self):
        with self.lock:
            items = list(self.items)
        cur = items[-1]
        msgs = []
        for i in items[:-1]:
            if i["role"] in ("user", "assistant") and (i.get("prompt") or i.get("text")):
                msgs.append({"role": i["role"], "content": i.get("prompt") or i["text"]})
        dropped = max(0, len(msgs) - HISTORY)
        msgs = msgs[-HISTORY:]
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
            dropped += 1
        if dropped:
            cur["note"] = f"대화가 길어 앞의 메시지 {dropped}개는 빼고 답했습니다. 새 주제라면 대화를 지우고 물어보세요."
        st = settings.get()
        saved = time.time()
        try:
            for piece in llm.stream(self.system(), msgs, "chat", st.get("effort_chat") or "medium",
                                    bool(st.get("web_search")), self.stop):
                with self.lock:
                    if isinstance(piece, dict):
                        cur["tools"].append(piece)
                    else:
                        cur["text"] += piece
                    self._bump()
                if time.time() - saved > SAVE_EVERY:
                    self._save()
                    saved = time.time()
            if self.stop.is_set():
                cur["text"] += "\n\n_(중단됨)_"
        except llm.LLMError as ex:
            cur["error"] = str(ex)
        except Exception as ex:  # noqa: BLE001
            cur["error"] = f"{type(ex).__name__}: {ex}"
        with self.lock:
            cur["streaming"] = False
            self.running = False
            self._bump()
        self._save()

    def cancel(self):
        self.stop.set()

    def clear(self):
        with self.lock:
            if self.running:
                return False
            self.items = []
            self.gen += 1
            self._bump()
        self._save()
        return True

    def markdown(self):
        """The conversation as a Markdown file."""
        title = self.p.meta().get("title") or self.p.meta().get("file") or "논문"
        out = [f"# 질문 기록 — {title}", ""]
        with self.lock:
            items = [dict(i) for i in self.items]
        for m in items:
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(m.get("at") or 0))
            if m["role"] == "user":
                out += [f"## 질문 ({when})", ""]
                if m.get("context"):
                    out += ["> " + m["context"].replace("\n", "\n> "), ""]
                out += [m["text"], ""]
            else:
                out += ["### 답변", "", m.get("text") or "", ""]
                if m.get("error"):
                    out += [f"_(오류: {m['error']})_", ""]
        pages = {u["id"]: u["page"] for u in (self.p.doc() or {}).get("units", [])}
        cite = lambda m: f"(¶{pages[m.group(1)] + 1}쪽)" if m.group(1) in pages else ""  # noqa: E731
        return re.sub(r"\[¶\s*(u\d+)\]", cite, "\n".join(out))


def of(paper):
    c = _sessions.get(paper.id)
    if c is None:
        c = _sessions[paper.id] = Chat(paper)
    return c
