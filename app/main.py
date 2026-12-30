import os
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

import core

DAILY_ASKS = int(os.getenv("DAILY_ASKS", "150"))  # protects the Free Edition quota; resets when the app restarts


class Ask(BaseModel):
    doc_id: str
    question: str = Field(min_length=3, max_length=300)


class Flag(Ask):
    answer: str = Field(max_length=1000)
    clause_id: int | None = None


def build(store):
    app = FastAPI(title="Fine Print")
    clauses, pages, terms = store.load()
    used = {"n": 0}

    def need(doc_id):
        if doc_id not in clauses:
            raise HTTPException(404, "Unknown agreement")

    @app.get("/")
    def home():
        return FileResponse(Path(__file__).parent / "index.html")

    @app.get("/api/cards")
    def cards():
        out = {}
        for t in terms:
            c = out.setdefault(t["doc_id"], {"doc_id": t["doc_id"], "issuer": t["issuer"], "card": t["card"], "terms": {}})
            c["terms"][t["term"]] = {"value": t["value"], "verified": t["verified"]}
        for d, c in out.items():
            c["pages"] = sorted(p for x, p in pages if x == d)
        return sorted(out.values(), key=lambda c: (c["issuer"], c["card"]))

    @lru_cache(maxsize=60)
    def image(uri):
        return store.image(uri)

    @app.get("/api/page/{doc_id}/{page}")
    def page(doc_id: str, page: int):
        uri = pages.get((doc_id, page))
        if not uri:
            raise HTTPException(404, "No such page")
        kind = "image/jpeg" if uri.lower().endswith(("jpg", "jpeg")) else "image/png"
        return Response(image(uri), media_type=kind, headers={"Cache-Control": "max-age=3600"})

    @lru_cache(maxsize=500)
    def cached(doc_id, question):
        if used["n"] >= DAILY_ASKS:
            raise HTTPException(429, "Question limit reached for now. Try a question someone already asked.")
        used["n"] += 1
        return core.answer(question, clauses[doc_id], store.ask)

    @app.post("/api/ask")
    def ask(a: Ask):
        need(a.doc_id)
        return cached(a.doc_id, " ".join(a.question.split()))

    @app.post("/api/flags")
    def add(f: Flag):
        need(f.doc_id)
        store.add_flag(f.doc_id, f.question, f.answer, f.clause_id)
        return {"ok": True}

    @app.get("/api/flags")
    def flags():
        return store.flags()

    return app


if os.getenv("WAREHOUSE_ID"):
    from store import Store
    app = build(Store())
