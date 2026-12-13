"""End-to-end API flows through FastAPI's TestClient."""

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def first_user(pt):
    return json.loads((ROOT / "data" / "generated" / f"users_{pt}.jsonl").read_text().splitlines()[3])["answers"]


def test_health_ready(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    r = client.get("/api/ready").json()
    assert r["products"]["credit_card"] == 40 and r["index"]["chunks"] > 500 and r["llm"]["provider"] == "none"


def test_products_and_catalog(client):
    ps = client.get("/api/products").json()
    assert {p["productType"] for p in ps} == {"credit_card", "health_insurance", "term_life", "personal_loan"}
    cat = client.get("/api/products/health_insurance/catalog").json()
    assert len(cat["items"]) == 30 and cat["fields"]


@pytest.mark.parametrize("pt", ["credit_card", "health_insurance", "term_life", "personal_loan"])
def test_full_guided_flow_with_buttons(client, pt):
    target = first_user(pt)
    r = client.post("/api/sessions", json={"productType": pt}).json()
    sid = r["sessionId"]
    steps = 0
    while r["question"]:
        q = r["question"]
        r = client.post(f"/api/sessions/{sid}/answer", json={"questionId": q["id"], "value": target[q["id"]]}).json()
        steps += 1
        assert steps <= 10
    assert r["status"] == "complete" and "results" in r
    for res in r["results"]:
        assert res["applyUrl"].startswith(f"/go/{pt}/")


def test_free_text_flow_and_faq_detour(client):
    r = client.post("/api/sessions", json={"productType": "credit_card"}).json()
    sid = r["sessionId"]
    r = client.post(f"/api/sessions/{sid}/message", json={"text": "around 60k per month"}).json()
    assert r["answers"]["income"] == "50k_100k" and r["question"]["id"] == "credit_score"
    r = client.post(f"/api/sessions/{sid}/message", json={"text": "what is a credit score?"}).json()
    assert r["messages"][0]["kind"] == "answer" and r["question"]["id"] == "credit_score"  # re-asked
    r = client.post(f"/api/sessions/{sid}/message", json={"text": "purple elephant"}).json()
    assert r["messages"][0]["kind"] == "clarify"
    r = client.post(f"/api/sessions/{sid}/back").json()
    assert r["question"]["id"] == "income"


def test_stateless_recommend_and_explain(client):
    a = first_user("personal_loan")
    r = client.post("/api/recommend", json={"productType": "personal_loan", "answers": a}).json()
    assert "results" in r
    if r["results"]:
        e = client.post("/api/explain", json={"productType": "personal_loan", "answers": a, "productId": r["results"][0]["productId"]}).json()
        assert e["mode"] == "template" and e["text"]


def test_recommend_missing_answers_422(client):
    r = client.post("/api/recommend", json={"productType": "credit_card", "answers": {"income": "25k_50k"}})
    assert r.status_code == 422


def test_ask_compare_search_route(client):
    assert client.post("/api/ask", json={"question": "What is FOIR?"}).json()["route"] == "qa"
    c = client.post("/api/compare", json={"productIds": ["nova-everyday-free", "orbit-first-credit"]}).json()
    assert c["table"]["products"] == ["Nova Everyday Free", "Orbit First Credit"]
    s = client.get("/api/search", params={"q": "maternity waiting period"}).json()
    assert s["hits"]
    assert client.post("/api/route", json={"text": "need mediclaim for my parents"}).json()["productType"] == "health_insurance"


def test_redirect_logs_and_redirects(client):
    r = client.get("/go/credit_card/nova-everyday-free?sid=abc", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].startswith("https://example.com/")
    stats = client.get("/api/admin/stats").json()
    assert any(e["type"] == "apply_click" for e in stats["live"]["events"])


def test_unknown_ids(client):
    assert client.get("/go/credit_card/not-a-card").status_code == 404
    assert client.post("/api/sessions/nope/back").status_code == 404


def test_web_pages(client):
    assert "FinMatch" in client.get("/").text
    assert "Admin" in client.get("/admin").text
