"""Chat orchestrator: one guided conversation per session.

Every user message goes through this decision ladder (cheapest + safest first):
  1. Structured answer (button click)               -> validate -> next question
  2. Free text -> deterministic parser              -> "40k", "amazon and myntra", "go back"
  3. Looks like a question ("what is co-pay?")      -> RAG answer, then re-ask the pending question
  4. LLM extraction (only if an LLM is configured)  -> value must be one of the allowed options
  5. Otherwise                                      -> polite clarification + options again
When all questions are answered -> hybrid recommender -> results (+ impressions logged).
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.container import Container
from app.core.parser import looks_like_question, parse_answer
from app.core.questionnaire import ValidationError
from app.llm.providers import LLMError
from app.rag import grounding


class SessionNotFound(KeyError):
    pass


class ChatService:
    def __init__(self, c: Container) -> None:
        self.c = c

    # ------------------------------------------------------------------ helpers
    def _session(self, sid: str) -> dict[str, Any]:
        s = self.c.db.get_session(sid)
        if not s:
            raise SessionNotFound(sid)
        return s

    def _response(self, s: dict[str, Any], messages: list[dict[str, Any]], log: bool = False) -> dict[str, Any]:
        m = self.c.registry.get(s["productType"])
        q = m.questionnaire
        nq = q.next_question(s["answers"])
        out: dict[str, Any] = {
            "sessionId": s["id"], "productType": s["productType"], "status": s["status"],
            "messages": messages, "progress": q.progress(s["answers"]),
            "question": nq.to_public() if nq else None, "answers": s["answers"],
            "answerSummary": q.describe_answers(s["answers"]),
        }
        if nq is None:
            out.update(self.results(s["id"], _session=s, log=log))
        return out

    def _advance(self, s: dict[str, Any], answers: dict[str, Any]) -> bool:
        """Persist answers; returns True when this step completed the questionnaire."""
        q = self.c.registry.get(s["productType"]).questionnaire
        was = s["status"]
        s["answers"] = answers
        s["status"] = "complete" if q.is_complete(answers) else "in_progress"
        self.c.db.save_session(s["id"], answers, s["status"])
        if s["status"] == "complete" and was != "complete":
            self.c.db.log("session_complete", s["id"], s["productType"])
            return True
        return False

    # ------------------------------------------------------------------ actions
    def start(self, product_type: str) -> dict[str, Any]:
        m = self.c.registry.get(product_type)
        sid = self.c.db.create_session(product_type)
        self.c.db.log("session_start", sid, product_type)
        intro = {"role": "bot", "kind": "intro", "text": m.questionnaire.intro}
        return self._response(self._session(sid), [intro])

    def answer(self, sid: str, question_id: str, value: Any) -> dict[str, Any]:
        s = self._session(sid)
        q = self.c.registry.get(s["productType"]).questionnaire
        try:
            answers = q.submit(s["answers"], question_id, value)
        except (ValidationError, KeyError) as exc:
            return self._response(s, [{"role": "bot", "kind": "error", "text": str(exc).strip("'")}])
        done = self._advance(s, answers)
        return self._response(s, [], log=done)

    def back(self, sid: str) -> dict[str, Any]:
        s = self._session(sid)
        q = self.c.registry.get(s["productType"]).questionnaire
        self._advance(s, q.back(s["answers"]))
        return self._response(s, [{"role": "bot", "kind": "info", "text": "No problem - let's redo that one."}])

    def message(self, sid: str, text: str) -> dict[str, Any]:
        s = self._session(sid)
        text = text.strip()[:500]
        m = self.c.registry.get(s["productType"])
        q = m.questionnaire
        nq = q.next_question(s["answers"])
        if re.search(r"\b(start over|restart|reset)\b", text, re.I):
            self._advance(s, {})
            return self._response(s, [{"role": "bot", "kind": "info", "text": "Starting over."}])
        if nq is None:  # flow complete: every message is a question about the results
            return self._response(s, [self._qa_message(text, s["productType"])])

        parsed = parse_answer(nq, text)
        if parsed.intent == "back":
            return self.back(sid)
        if parsed.intent == "answer":
            try:
                answers = q.submit(s["answers"], nq.id, parsed.value)
                done = self._advance(s, answers)
                label = ", ".join(nq.option(v).label for v in (parsed.value if isinstance(parsed.value, list) else [parsed.value]))
                return self._response(s, [{"role": "bot", "kind": "ack", "text": f"Got it: {label}."}], log=done)
            except ValidationError:
                pass
        if looks_like_question(text):
            msg = self._qa_message(text, s["productType"])
            return self._response(s, [msg, {"role": "bot", "kind": "info", "text": "Now, back to your question:"}])
        extracted = self._llm_extract(nq, text)
        if extracted is not None:
            try:
                answers = q.submit(s["answers"], nq.id, extracted)
                done = self._advance(s, answers)
                return self._response(s, [{"role": "bot", "kind": "ack", "text": "Got it (understood with AI)."}], log=done)
            except ValidationError:
                pass
        hint = "Please pick one of the options below" + (" (you can choose several)." if nq.type == "multi" else ".")
        return self._response(s, [{"role": "bot", "kind": "clarify", "text": f"Sorry, I didn't quite get that. {hint}"}])

    def _qa_message(self, text: str, product_type: str) -> dict[str, Any]:
        ans = self.c.qa.ask(text, product_type)
        self.c.db.log("ask", None, product_type, payload={"q": text[:120], "route": ans.route, "mode": ans.mode})
        return {"role": "bot", "kind": "answer", "text": ans.text, "answer": ans.to_dict()}

    def _llm_extract(self, question, text: str) -> Any:
        if not self.c.llm.enabled:
            return None
        allowed = [{"value": o.value, "label": o.label} for o in question.options]
        system = ("You map a user's reply to questionnaire options. Reply with JSON only: "
                  '{"value": <option value, or list of values for multi-select, or null if unclear>}.')
        user = f"Question: {question.text}\nType: {question.type}\nOptions: {json.dumps(allowed)}\nUser reply: {text}"
        try:
            raw = self.c.llm.generate(system, user, max_tokens=60, temperature=0)
            match = re.search(r"\{.*\}", raw, re.S)
            value = json.loads(match.group(0)).get("value") if match else None
        except (LLMError, ValueError, AttributeError):
            return None
        vals = value if isinstance(value, list) else [value]
        if value is None or not all(v in question.values for v in vals):
            return None  # never accept values outside the allowed list
        return value

    # ------------------------------------------------------------------ results
    def results(self, sid: str, _session: dict[str, Any] | None = None, log: bool = False) -> dict[str, Any]:
        s = _session or self._session(sid)
        m = self.c.registry.get(s["productType"])
        if not m.questionnaire.is_complete(s["answers"]):
            return {"results": [], "message": "Questionnaire not complete yet."}
        out = self.c.recommender.recommend(m, s["answers"])
        results = []
        for r in out.results:
            d = r.to_dict()
            d["applyUrl"] = f"/go/{m.product_type}/{r.product_id}?sid={sid}"
            results.append(d)
            if log:
                self.c.db.log("impression", sid, m.product_type, r.product_id, {"rank": r.rank, "score": r.score})
        return {"results": results, "closestMatches": out.closest_matches, "engineVersion": out.engine_version,
                "resultMessage": out.message, "excludedCount": len(out.excluded)}

    def explain(self, product_type: str, answers: dict[str, Any], product_id: str) -> dict[str, Any]:
        """Personalised 'why this product' paragraph. LLM if available (verified), else template."""
        m = self.c.registry.get(product_type)
        out = self.c.recommender.recommend(m, answers, top_n=10)
        rec = next((r for r in out.results if r.product_id == product_id), None)
        if rec is None:
            return {"text": "This product is not among the eligible options for your answers.", "mode": "none"}
        template = " ".join(rec.reasons)
        if not self.c.llm.enabled:
            return {"text": template, "mode": "template"}
        facts = json.dumps(rec.facts) + " " + " ".join(rec.reasons + [mt.value for mt in rec.metrics])
        profile = "; ".join(f"{x['question']} {x['answer']}" for x in m.questionnaire.describe_answers(answers))
        system = ("You are a helpful financial product advisor. Write 2-3 short sentences explaining why this product suits "
                  "the user. Use ONLY the FACTS. Do not add numbers that are not in FACTS. No guarantees. Plain English.")
        user = f"PRODUCT: {rec.name} by {rec.provider}\nUSER PROFILE: {profile}\nFACTS: {facts}"
        try:
            text = self.c.llm.generate(system, user, max_tokens=160)
            ok, why = grounding.check(text, facts + " " + rec.name)
            if ok:
                return {"text": text, "mode": "llm", "grounding": "verified"}
            return {"text": template, "mode": "template", "grounding": f"llm rejected - {why}"}
        except LLMError as exc:
            return {"text": template, "mode": "template", "grounding": f"llm unavailable - {exc}"}
