"""Config-driven questionnaire state machine (product-agnostic).

A questionnaire is plain JSON (data/questionnaires/<product>.json). This module only
interprets it, so adding a new product never requires changing this file.

Rules (ported from CardWise spec docs/04 §1):
- next_question() returns the first unanswered question, in file order, whose ``askIf`` holds.
- submit() validates the value against the options and (multi) maxSelect.
- Changing an earlier answer drops answers to questions whose ``askIf`` no longer holds.
- back() removes the most recent answer.
Pure functions over plain dicts: no I/O, fully unit-tested.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

Answer = str | list[str]


class ValidationError(ValueError):
    """Raised when an answer is not valid for a question."""


@dataclass(frozen=True)
class Option:
    value: str
    label: str
    meta: dict[str, Any] = field(default_factory=dict)
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    type: str  # single | multi | boolean
    options: tuple[Option, ...]
    help: str = ""
    max_select: int | None = None
    ask_if: dict[str, Any] | None = None

    def option(self, value: str) -> Option:
        for opt in self.options:
            if opt.value == value:
                return opt
        raise KeyError(f"{self.id}: unknown option {value!r}")

    @property
    def values(self) -> list[str]:
        return [o.value for o in self.options]

    def to_public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "type": self.type,
            "help": self.help,
            "maxSelect": self.max_select,
            "options": [{"value": o.value, "label": o.label} for o in self.options],
        }


@dataclass(frozen=True)
class Questionnaire:
    product_type: str
    title: str
    intro: str
    questions: tuple[Question, ...]

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, path: Path) -> Questionnaire:
        raw = json.loads(path.read_text(encoding="utf-8"))
        questions = []
        for q in raw["questions"]:
            opts = []
            for o in q["options"]:
                meta = {k: v for k, v in o.items() if k not in {"value", "label", "aliases"}}
                opts.append(Option(o["value"], o["label"], meta, tuple(o.get("aliases", []))))
            questions.append(
                Question(
                    id=q["id"],
                    text=q["text"],
                    type=q["type"],
                    options=tuple(opts),
                    help=q.get("help", ""),
                    max_select=q.get("maxSelect"),
                    ask_if=q.get("askIf"),
                )
            )
        ids = [q.id for q in questions]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{path}: duplicate question ids")
        return cls(raw["productType"], raw["title"], raw.get("intro", ""), tuple(questions))

    def get(self, question_id: str) -> Question:
        for q in self.questions:
            if q.id == question_id:
                return q
        raise KeyError(question_id)

    # ------------------------------------------------------------ state machine
    @staticmethod
    def _condition_holds(cond: dict[str, Any] | None, answers: dict[str, Answer]) -> bool:
        if not cond:
            return True
        value = answers.get(cond["questionId"])
        if value is None:
            return False
        if "equals" in cond:
            return value == cond["equals"]
        if "in" in cond:
            return value in cond["in"]
        if "notIn" in cond:
            return value not in cond["notIn"]
        return True

    def applicable(self, answers: dict[str, Answer]) -> list[Question]:
        return [q for q in self.questions if self._condition_holds(q.ask_if, answers)]

    def next_question(self, answers: dict[str, Answer]) -> Question | None:
        for q in self.applicable(answers):
            if q.id not in answers:
                return q
        return None

    def progress(self, answers: dict[str, Answer]) -> dict[str, int]:
        applicable = self.applicable(answers)
        done = sum(1 for q in applicable if q.id in answers)
        return {"answered": done, "total": len(applicable)}

    def validate(self, question: Question, value: Answer) -> Answer:
        allowed = set(question.values)
        if question.type == "multi":
            if isinstance(value, str):
                value = [value]
            if not value:
                raise ValidationError("Please choose at least one option.")
            deduped = list(dict.fromkeys(value))
            bad = [v for v in deduped if v not in allowed]
            if bad:
                raise ValidationError(f"Unknown option(s): {', '.join(bad)}")
            if question.max_select and len(deduped) > question.max_select:
                raise ValidationError(f"Please choose at most {question.max_select}.")
            # Keep option order stable so the same answers always give the same session state.
            return [v for v in question.values if v in deduped]
        if isinstance(value, list):
            if len(value) != 1:
                raise ValidationError("Please choose exactly one option.")
            value = value[0]
        if value not in allowed:
            raise ValidationError(f"Unknown option: {value}")
        return value

    def submit(self, answers: dict[str, Answer], question_id: str, value: Answer) -> dict[str, Answer]:
        question = self.get(question_id)
        if not self._condition_holds(question.ask_if, answers):
            raise ValidationError(f"Question {question_id} does not apply to your earlier answers.")
        new_answers = dict(answers)
        new_answers[question_id] = self.validate(question, value)
        return self._prune(new_answers)

    def back(self, answers: dict[str, Answer]) -> dict[str, Answer]:
        if not answers:
            return {}
        order = [q.id for q in self.questions]
        last = max(answers, key=order.index)
        new_answers = {k: v for k, v in answers.items() if k != last}
        return self._prune(new_answers)

    def _prune(self, answers: dict[str, Answer]) -> dict[str, Answer]:
        """Drop answers whose askIf no longer holds (repeat until stable)."""
        changed = True
        while changed:
            changed = False
            for q in self.questions:
                if q.id in answers and not self._condition_holds(q.ask_if, answers):
                    answers = {k: v for k, v in answers.items() if k != q.id}
                    changed = True
        return answers

    def is_complete(self, answers: dict[str, Answer]) -> bool:
        return self.next_question(answers) is None

    def describe_answers(self, answers: dict[str, Answer]) -> list[dict[str, str]]:
        """Human-readable answer summary (used in UI and LLM prompts)."""
        out = []
        for q in self.questions:
            if q.id not in answers:
                continue
            v = answers[q.id]
            labels = [q.option(x).label for x in (v if isinstance(v, list) else [v])]
            out.append({"question": q.text, "answer": ", ".join(labels), "id": q.id})
        return out
