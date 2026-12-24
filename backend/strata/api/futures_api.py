"""V13: routes for the futures pages (/futures and the result page of a futures study or backtest).

/api/lib lists futures results with the rest of the library; these routes give what a futures page needs beyond that: the
instruments, sessions and stored series in words, loading the collected sample (only on an explicit confirmation), importing a
file (a preview with its quality report first, then a commit), one futures result laid out for its page, the bars of one trade
date around a trade or a row, and a backtest's own entries held on both sides. Everything is built by strata.futures.web.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from strata.api.research_api import J
from strata.futures import web as W

router = APIRouter(prefix="/api/futures")

MAX_UPLOAD = 512 * 1024 * 1024  # a year of one-minute bars as CSV is about 30 MB; this refuses only the absurd


def _answer(fn):
    try:
        return J(fn())
    except W.WebError as e:
        raise HTTPException(status_code=e.status, detail=e.message)


class Confirm(BaseModel):
    confirm: bool = False


class Commit(BaseModel):
    token: str = ""
    replace: bool = False  # S2-3: merging into a dataset of the same id (replacing its bars at the file's times) only when the user said so


@router.get("/overview")
def futures_overview():
    from strata.api.settings import own_clock
    return _answer(lambda: {**W.overview(), "own_clock": own_clock()})


@router.post("/sample/load")
def futures_load_sample(body: Confirm):
    return _answer(lambda: W.load_sample(body.confirm))


@router.post("/import/preview")
async def futures_import_preview(file: UploadFile = File(...), root: str = Form(""), kind: str = Form("contract"), contract: Optional[str] = Form(None),
                                 tz: str = Form("UTC"), stamp: str = Form("start"), res: Optional[str] = Form(None), label: Optional[str] = Form(None)):
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="The file is larger than 512 MB: split it by year and import each part.")
    args = {"root": root, "kind": kind, "contract": contract, "tz": tz, "stamp": stamp, "res": res, "label": label}
    return _answer(lambda: W.preview_import(file.filename or "", data, args))


@router.post("/import/commit")
def futures_import_commit(body: Commit):
    return _answer(lambda: W.commit_import(body.token, body.replace))


@router.get("/results/{rid}")
def futures_result(rid: str):
    return _answer(lambda: W.result_page(rid))


@router.get("/results/{rid}/same-entries")
def futures_same_entries(rid: str):
    return _answer(lambda: W.same_entries(rid))


@router.get("/results/{rid}/bars")
def futures_result_bars(rid: str, date: str, minutes: Optional[int] = None):
    return _answer(lambda: W.bars(rid, date, minutes))
