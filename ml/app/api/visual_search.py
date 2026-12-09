from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app.schemas.visual_search import VisualSearchResponse
from app.services.visual_search import MAX_IMAGE_BYTES, VisualSearchUnavailable, decode_image

router = APIRouter(prefix="/api/v1/visual-search", tags=["visual-search"])


@router.get("/ready")
async def readiness(request: Request):
    service = request.app.state.visual_search_service
    try:
        await run_in_threadpool(service.load_index)
    except VisualSearchUnavailable:
        return JSONResponse(status_code=503, content={"status": "not_ready", "index": "unavailable", "model_loaded": service.model is not None})
    return {"status": "ready" if service.model is not None else "model_not_loaded", "index": "available", "model_loaded": service.model is not None}


@router.post("/search", response_model=VisualSearchResponse)
async def search(
    request: Request,
    file: UploadFile = File(...),
    top_k: int = Query(default=8, ge=1, le=50),
    minimum_similarity: float = Query(default=-1.0, ge=-1.0, le=1.0),
):
    if file.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        return JSONResponse(status_code=415, content={"message": "Only JPEG, PNG, and WebP images are allowed"})
    contents = await file.read(MAX_IMAGE_BYTES + 1)
    if len(contents) > MAX_IMAGE_BYTES:
        return JSONResponse(status_code=413, content={"message": "Image exceeds the 5 MB limit"})
    try:
        image = await run_in_threadpool(decode_image, contents)
        return await run_in_threadpool(request.app.state.visual_search_service.search, image, top_k, minimum_similarity)
    except ValueError:
        return JSONResponse(status_code=422, content={"message": "The uploaded file contains invalid image data"})
    except VisualSearchUnavailable:
        return JSONResponse(status_code=503, content={"message": "Visual search model or index is unavailable"})
