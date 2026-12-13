"""FinMatch HTTP API + web UI (FastAPI).

One process serves the JSON API (/api/*), the redirect tracker (/go/*), interactive API docs
(/docs) and the single-page web app (/). The same API can serve a React Native app or the
existing Next.js site later - the UI holds no business logic.
"""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import get_settings
from app.container import Container, build
from app.services.chat import ChatService, SessionNotFound

logging.basicConfig(level=get_settings().LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("finmatch.api")
WEB = Path(__file__).parent / "web"
STATE: dict[str, Any] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    c = build()
    STATE["c"], STATE["chat"] = c, ChatService(c)
    yield


app = FastAPI(title="FinMatch API", version="1.0.0", lifespan=lifespan,
              description="Multi-product financial recommendation engine + RAG assistant (synthetic data).")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().CORS_ORIGINS.split(",")],
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    t0 = time.perf_counter()
    response = await call_next(request)
    response.headers["x-request-id"] = rid
    response.headers["x-content-type-options"] = "nosniff"
    response.headers["referrer-policy"] = "strict-origin-when-cross-origin"
    if request.url.path.startswith("/api"):
        log.info("%s %s %s %dms rid=%s", request.method, request.url.path, response.status_code,
                 (time.perf_counter() - t0) * 1000, rid)
    return response


def C() -> Container:
    return STATE["c"]


def chat() -> ChatService:
    return STATE["chat"]


@app.exception_handler(SessionNotFound)
async def _session_missing(_: Request, exc: SessionNotFound):
    return JSONResponse(status_code=404, content={"error": "session_not_found", "detail": "Session expired - please start again."})


@app.exception_handler(KeyError)
async def _unknown(_: Request, exc: KeyError):
    return JSONResponse(status_code=404, content={"error": "not_found", "detail": f"Unknown id: {exc}"})


# ------------------------------------------------------------------ models
class StartReq(BaseModel):
    productType: str


class AnswerReq(BaseModel):
    questionId: str
    value: str | list[str]


class MessageReq(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class AskReq(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    productType: str | None = None


class RecommendReq(BaseModel):
    productType: str
    answers: dict[str, str | list[str]]
    topN: int = Field(3, ge=1, le=10)


class ExplainReq(BaseModel):
    productType: str
    answers: dict[str, str | list[str]]
    productId: str


class CompareReq(BaseModel):
    productIds: list[str] = Field(min_length=2, max_length=4)


class RouteReq(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class FeedbackReq(BaseModel):
    sessionId: str | None = None
    productId: str | None = None
    helpful: bool
    comment: str | None = Field(None, max_length=300)


# ------------------------------------------------------------------ health
@app.get("/api/health", tags=["ops"])
def health():
    return {"status": "ok"}


@app.get("/api/ready", tags=["ops"])
def ready(c: Container = Depends(C)):
    st = c.llm.status()
    return {"status": "ready", "startupMs": c.startup_ms, "products": {m.product_type: len(m.catalog) for m in c.registry},
            "index": c.index.stats(), "llm": st.__dict__, "collaborative": c.collab.stats,
            "collabWeight": c.settings.COLLAB_WEIGHT}


# ------------------------------------------------------------------ catalog
@app.get("/api/products", tags=["catalog"])
def products(c: Container = Depends(C)):
    return [m.describe() for m in c.registry]


@app.get("/api/products/{product_type}/questionnaire", tags=["catalog"])
def questionnaire(product_type: str, c: Container = Depends(C)):
    q = c.registry.get(product_type).questionnaire
    return {"productType": product_type, "title": q.title, "intro": q.intro, "questions": [x.to_public() for x in q.questions]}


@app.get("/api/products/{product_type}/catalog", tags=["catalog"])
def catalog(product_type: str, c: Container = Depends(C)):
    m = c.registry.get(product_type)
    return {"productType": product_type, "fields": [{"key": k, "label": lbl} for k, lbl in m.compare_fields()],
            "items": [m.summary(i) for i in m.catalog]}


@app.get("/api/products/{product_type}/items/{item_id}", tags=["catalog"])
def item(product_type: str, item_id: str, c: Container = Depends(C)):
    m = c.registry.get(product_type)
    it = m.by_id[item_id]
    return {"summary": m.summary(it), "raw": it, "chunks": [d.__dict__ for d in m.to_documents(it)]}


# ------------------------------------------------------------------ guided chat
@app.post("/api/sessions", tags=["chat"])
def start(req: StartReq, s: ChatService = Depends(chat)):
    return s.start(req.productType)


@app.get("/api/sessions/{sid}", tags=["chat"])
def get_session(sid: str, s: ChatService = Depends(chat)):
    return s._response(s._session(sid), [])


@app.post("/api/sessions/{sid}/answer", tags=["chat"])
def answer(sid: str, req: AnswerReq, s: ChatService = Depends(chat)):
    return s.answer(sid, req.questionId, req.value)


@app.post("/api/sessions/{sid}/message", tags=["chat"])
def message(sid: str, req: MessageReq, s: ChatService = Depends(chat)):
    return s.message(sid, req.text)


@app.post("/api/sessions/{sid}/back", tags=["chat"])
def back(sid: str, s: ChatService = Depends(chat)):
    return s.back(sid)


@app.get("/api/sessions/{sid}/results", tags=["chat"])
def results(sid: str, s: ChatService = Depends(chat)):
    return s.results(sid)


# ------------------------------------------------------------------ stateless + RAG
@app.post("/api/recommend", tags=["recommend"])
def recommend(req: RecommendReq, c: Container = Depends(C)):
    """Stateless: send all answers at once (for partners, mobile apps, batch scoring)."""
    m = c.registry.get(req.productType)
    q = m.questionnaire
    answers: dict = {}
    try:
        for question in q.questions:  # questionnaire order, so askIf conditions resolve correctly
            if question.id in req.answers and q._condition_holds(question.ask_if, answers):
                answers = q.submit(answers, question.id, req.answers[question.id])
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc
    missing = [x.id for x in q.applicable(answers) if x.id not in answers]
    if missing:
        raise HTTPException(422, f"Missing answers: {', '.join(missing)}")
    out = c.recommender.recommend(m, answers, req.topN)
    return {"engineVersion": out.engine_version, "closestMatches": out.closest_matches, "message": out.message,
            "results": [r.to_dict() for r in out.results], "excluded": out.excluded}


@app.post("/api/explain", tags=["recommend"])
def explain(req: ExplainReq, s: ChatService = Depends(chat)):
    return s.explain(req.productType, req.answers, req.productId)


@app.post("/api/ask", tags=["rag"])
def ask(req: AskReq, c: Container = Depends(C)):
    ans = c.qa.ask(req.question, req.productType)
    c.db.log("ask", None, ans.product_type, payload={"q": req.question[:120], "route": ans.route, "mode": ans.mode})
    return ans.to_dict()


@app.post("/api/compare", tags=["rag"])
def compare(req: CompareReq, c: Container = Depends(C)):
    return c.qa.compare(req.productIds).to_dict()


@app.get("/api/search", tags=["rag"])
def search(q: str, productType: str | None = None, k: int = 8, c: Container = Depends(C)):
    """Retrieval debugger: raw hybrid search hits with every ranker's signal."""
    hits = c.index.search(q, k=k, product_types={productType} if productType else None, gate=False)
    return {"query": q, "mode": c.index.mode, "minRelevance": c.settings.RAG_MIN_SCORE, "hits": [h.to_dict() for h in hits]}


@app.post("/api/route", tags=["rag"])
def route(req: RouteReq, c: Container = Depends(C)):
    """Landing-page smart input: 'I need cover for my parents' -> health_insurance."""
    ents = c.qa.entities(req.text)
    pt = (ents[0][0] if ents else None) or c.qa.detect_product_type(req.text)
    if pt:
        m = c.registry.get(pt)
        return {"productType": pt, "reply": f"Sounds like you're looking for {m.display_name.lower()}. Let's find the right one."}
    return {"productType": None, "reply": "I can help with credit cards, health insurance, term life insurance and personal loans. Which one?"}


@app.post("/api/feedback", tags=["chat"])
def feedback(req: FeedbackReq, c: Container = Depends(C)):
    c.db.log("feedback", req.sessionId, None, req.productId, {"helpful": req.helpful, "comment": (req.comment or "")[:300]})
    return {"ok": True}


# ------------------------------------------------------------------ admin
def admin_guard(x_admin_token: str | None = Header(None), c: Container = Depends(C)):
    if c.settings.ADMIN_TOKEN and x_admin_token != c.settings.ADMIN_TOKEN:
        raise HTTPException(401, "admin token required")


@app.get("/api/admin/stats", tags=["admin"], dependencies=[Depends(admin_guard)])
def admin_stats(c: Container = Depends(C)):
    import json as _json

    manifest = _json.loads((c.settings.DATA_DIR / "generated" / "manifest.json").read_text())
    top = {pt: [{"productId": pid, "lift": round(v, 2)} for pid, v in c.collab.top_global(pt)] for pt in c.registry.modules}
    return {"live": c.db.stats(), "synthetic": manifest, "communityTop": top, "index": c.index.stats(), "llm": c.llm.status().__dict__}


# ------------------------------------------------------------------ redirect (selling proposition)
@app.get("/go/{product_type}/{item_id}", tags=["redirect"])
def go(product_type: str, item_id: str, sid: str | None = None, c: Container = Depends(C)):
    m = c.registry.get(product_type)
    it = m.by_id[item_id]
    url = it["applyUrl"]
    allowed = {h.strip() for h in c.settings.REDIRECT_ALLOWED_HOSTS.split(",")}
    if urlparse(url).hostname not in allowed:  # never become an open redirect
        raise HTTPException(400, "redirect host not allowed")
    c.db.log("apply_click", sid, product_type, item_id)
    return RedirectResponse(url, status_code=302)


# ------------------------------------------------------------------ web UI
app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(WEB / "index.html")


@app.get("/admin", include_in_schema=False)
def admin_page():
    return FileResponse(WEB / "admin.html")
