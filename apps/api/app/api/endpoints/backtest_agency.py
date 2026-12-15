"""
Market AI — Independent Backtest Agency endpoints.
    POST /backtest-agency/run         -> start an audit of every firm call (background)
    GET  /backtest-agency/status      -> running? last error
    GET  /backtest-agency/latest      -> latest full report (JSON incl. markdown)
    GET  /backtest-agency/reports     -> list of saved reports
    GET  /backtest-agency/reports/{f} -> download a saved markdown report
"""

import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse

from apps.api.app.core.security import require_api_key
from services.backtest_agency.agency import REPORT_DIR, BacktestAgency, latest_report, list_reports

router = APIRouter(prefix="/backtest-agency", tags=["Independent Backtest Agency"])
_STATE = {"running": False, "error": None}


async def run_audit() -> None:
    if _STATE["running"]:
        return
    _STATE.update(running=True, error=None)
    try:
        await BacktestAgency().run()
    except Exception as exc:  # noqa: BLE001
        _STATE["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        _STATE["running"] = False


@router.post("/run", dependencies=[Depends(require_api_key)])
async def run():
    if _STATE["running"]:
        return {"status": "already running"}
    asyncio.create_task(run_audit())
    return {"status": "started"}


@router.get("/status")
async def status():
    return {**_STATE, "reports": len(list_reports())}


@router.get("/latest")
async def latest():
    r = latest_report()
    if not r:
        raise HTTPException(404, "No backtest report yet. Run one first.")
    return r


@router.get("/reports")
async def reports():
    return list_reports()


@router.get("/reports/{name}", response_class=PlainTextResponse)
async def report_file(name: str):
    p = REPORT_DIR / Path(name).name
    if not p.exists() or p.suffix != ".md":
        raise HTTPException(404, "Report not found")
    return p.read_text(encoding="utf-8")
