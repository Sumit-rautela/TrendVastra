import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.health import router as health_router
from app.config import Settings
from app.dependencies import get_settings
from app.schemas.health import ServiceInfoResponse
from app.api.classification import router as classification_router
from app.api.visual_search import router as visual_search_router
from app.api.stylist import router as stylist_router
from app.services.classification import ClassificationService
from app.services.visual_search import VisualSearchService
from app.services.stylist import LocalStylistProvider

settings = get_settings()

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    classifier = ClassificationService(
        checkpoint_path=settings.resolved_classification_checkpoint,
        threshold=settings.classification_threshold,
        top_k=settings.classification_top_k,
        mapping_path=settings.classification_mapping,
    )
    loaded = classifier.load()
    app.state.classification_service = classifier
    app.state.settings = settings
    app.state.visual_search_service = VisualSearchService(settings.visual_search_index_dir)
    app.state.stylist_provider = (
        LocalStylistProvider(settings.stylist_model, settings.stylist_model_revision)
        if settings.stylist_provider == "local" else None
    )
    if not loaded:
        logger.warning(
            "%s; inference is disabled",
            classifier.unavailable_message,
        )
    if classifier.label_mappings_status == "unavailable":
        logger.warning("Classification label mappings are unavailable")
    elif classifier.label_mappings_status == "partial":
        logger.info(
            "Classification label mappings are partial; unmapped tag fields: %s",
            ", ".join(classifier.unmapped_tag_fields),
        )
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)
app.include_router(health_router)
app.include_router(classification_router)
app.include_router(visual_search_router)
app.include_router(stylist_router)


@app.get("/", response_model=ServiceInfoResponse)
async def root(
    app_settings: Settings = Depends(get_settings),
) -> ServiceInfoResponse:
    return ServiceInfoResponse(
        status="running",
        service=app_settings.app_name,
        version=app_settings.app_version,
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(
    request: Request, exc: Exception
) -> JSONResponse:
    logger.error(
        "Unhandled error while processing %s %s",
        request.method,
        request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(
        status_code=500,
        content={"status": "error", "message": "Internal server error"},
    )
