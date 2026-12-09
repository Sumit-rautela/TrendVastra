import asyncio

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app.schemas.stylist import StylistRequest, StylistResponse
from app.services.stylist import StylistInvalidResponse, StylistUnavailable

router = APIRouter(prefix="/api/v1/stylist", tags=["stylist"])


@router.post("/reply", response_model=StylistResponse)
async def stylist_reply(payload: StylistRequest, request: Request):
    provider = request.app.state.stylist_provider
    if provider is None:
        return JSONResponse(status_code=503, content={"message": "Stylist provider is not configured"})
    try:
        return await asyncio.wait_for(run_in_threadpool(provider.generate, payload), timeout=120)
    except TimeoutError:
        return JSONResponse(status_code=504, content={"message": "Stylist response timed out"})
    except StylistUnavailable:
        return JSONResponse(status_code=503, content={"message": "Stylist provider is unavailable"})
    except StylistInvalidResponse:
        return JSONResponse(status_code=502, content={"message": "Stylist returned an invalid response"})
