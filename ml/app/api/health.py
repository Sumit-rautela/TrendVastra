from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.config import Settings
from app.dependencies import get_settings
from app.schemas.health import HealthResponse, ReadinessResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health(
    app_settings: Settings = Depends(get_settings),
) -> HealthResponse:
    return HealthResponse(
        status="healthy",
        service=app_settings.app_name,
        version=app_settings.app_version,
    )


@router.get("/ready", response_model=ReadinessResponse)
async def readiness(request: Request) -> JSONResponse:
    classifier = getattr(request.app.state, "classification_service", None)
    model_loaded = classifier is not None and classifier.model is not None
    checkpoint_status = (
        classifier.checkpoint_status if classifier is not None else "unavailable"
    )
    label_mappings_status = (
        classifier.label_mappings_status if classifier is not None else "unavailable"
    )
    unmapped_tag_fields = (
        classifier.unmapped_tag_fields if classifier is not None else []
    )
    status_value = (
        "not_ready"
        if not model_loaded
        else "degraded"
        if label_mappings_status != "available"
        else "ready"
    )
    response = ReadinessResponse(
        status=status_value,
        service_alive=True,
        inference_ready=model_loaded,
        checkpoint_status=checkpoint_status,
        label_mappings_status=label_mappings_status,
        unmapped_tag_fields=unmapped_tag_fields,
        message=(
            classifier.unavailable_message
            if classifier is not None and not model_loaded
            else classifier.label_mapping_message
            if classifier is not None and label_mappings_status == "unavailable"
            else None
        ),
    )
    return JSONResponse(
        status_code=503 if not model_loaded else 200,
        content=response.model_dump(),
    )
