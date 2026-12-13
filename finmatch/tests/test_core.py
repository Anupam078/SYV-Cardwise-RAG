"""Questionnaire state machine + deterministic parser."""

from pathlib import Path

import pytest

from app.core.parser import looks_like_question, parse_amount, parse_answer
from app.core.questionnaire import Questionnaire, ValidationError

Q = Path(__file__).resolve().parent.parent / "data" / "questionnaires"


@pytest.fixture(scope="module")
def cc():
    return Questionnaire.load(Q / "credit_card.json")


@pytest.mark.parametrize("name", ["credit_card", "health_insurance", "term_life", "personal_loan"])
def test_all_questionnaires_load(name):
    q = Questionnaire.load(Q / f"{name}.json")
    assert q.product_type == name and 6 <= len(q.questions) <= 10


def test_ask_if_and_paths(cc):
    a = {}
    for qid, v in [("income", "25k_50k"), ("credit_score", "750_plus"), ("monthly_spend", "10k_25k"), ("online_shopper", "no")]:
        a = cc.submit(a, qid, v)
    assert cc.next_question(a).id == "categories"  # platforms skipped
    assert cc.progress(a)["total"] == 9
    a2 = cc.submit(a, "online_shopper", "yes")
    assert cc.next_question(a2).id == "platforms" and cc.progress(a2)["total"] == 10


def test_changing_answer_drops_dependent(cc):
    a = cc.submit({}, "online_shopper", "yes")
    a = cc.submit(a, "platforms", ["amazon"])
    a = cc.submit(a, "online_shopper", "no")
    assert "platforms" not in a


def test_validation(cc):
    with pytest.raises(ValidationError):
        cc.submit({}, "income", "a_billion")
    with pytest.raises(ValidationError):
        cc.submit({}, "categories", ["dining", "fuel", "travel", "groceries"])  # maxSelect 3
    assert cc.submit({}, "categories", ["fuel", "dining"])["categories"] == ["dining", "fuel"]  # stable order


def test_back(cc):
    a = cc.submit(cc.submit({}, "income", "25k_50k"), "credit_score", "dont_know")
    assert cc.back(a) == {"income": "25k_50k"}
    assert cc.back({}) == {}


@pytest.mark.parametrize("text,amount", [("40k", 40000), ("Rs 1,00,000", 100000), ("1.5 lakh", 150000), ("2 crore", 20000000), ("₹35000", 35000)])
def test_parse_amount(text, amount):
    assert parse_amount(text) == amount


def test_parse_answers(cc):
    assert parse_answer(cc.get("income"), "about 40k a month").value == "25k_50k"
    assert parse_answer(cc.get("income"), "2.5 lakh").value == "above_200k"
    assert parse_answer(cc.get("online_shopper"), "yeah").value == "yes"
    assert set(parse_answer(cc.get("platforms"), "mostly amazon and myntra").value) == {"amazon", "myntra"}
    assert set(parse_answer(cc.get("categories"), "petrol and swiggy").value) == {"dining", "fuel"}
    assert parse_answer(cc.get("credit_score"), "780").value == "750_plus"
    assert parse_answer(cc.get("fee_tolerance"), "lifetime free please").value == "free_only"
    assert parse_answer(cc.get("income"), "go back").intent == "back"
    assert parse_answer(cc.get("income"), "start over").intent == "restart"
    assert parse_answer(cc.get("income"), "banana").intent == "none"


def test_question_detection():
    assert looks_like_question("what is a joining fee")
    assert looks_like_question("is lounge access free?")
    assert not looks_like_question("40k")
