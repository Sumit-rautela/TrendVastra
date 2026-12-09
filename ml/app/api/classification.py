from io import BytesIO
import warnings
from typing import Any

from fastapi import APIRouter, File, Request, UploadFile, status
from fastapi.responses import JSONResponse
from PIL import Image, UnidentifiedImageError

from app.schemas.classification import ClassificationResponse
from app.services.classification import CheckpointUnavailableError

router = APIRouter(prefix="/api/v1/classification", tags=["classification"])
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


@router.post(
    "/predict",
    response_model=ClassificationResponse,
    response_model_exclude_unset=True,
)
async def predict(
    request: Request,
    file: UploadFile = File(...),
    include_all_attributes: bool = False,
) -> Any:
    extension = (("." + file.filename.rsplit(".", 1)[-1]) if file.filename and "." in file.filename else "")
    if file.content_type not in ALLOWED_TYPES or extension.lower() not in ALLOWED_EXTENSIONS:
        return JSONResponse(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            content={"status": "error", "message": "Only JPEG, PNG, and WebP images are allowed"},
        )

    settings = request.app.state.settings
    max_file_size = settings.classification_max_file_size
    contents = await file.read(max_file_size + 1)
    if len(contents) > max_file_size:
        return JSONResponse(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            content={"status": "error", "message": "Image exceeds the configured size limit"},
        )

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(contents)) as image:
                width, height = image.size
                if (
                    width > settings.classification_max_image_dimension
                    or height > settings.classification_max_image_dimension
                    or width * height > settings.classification_max_image_pixels
                ):
                    return JSONResponse(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        content={"status": "error", "message": "Image dimensions exceed the configured limit"},
                    )
                image.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning, OSError, ValueError):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"status": "error", "message": "The uploaded file contains invalid image data"},
        )

    classifier = request.app.state.classification_service
    try:
        result = (
            classifier.predict(contents, include_all_attributes=True)
            if include_all_attributes
            else classifier.predict(contents)
        )
        return ClassificationResponse(**result)
    except CheckpointUnavailableError:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "unavailable",
                "message": classifier.unavailable_message,
            },
        )
    except ValueError:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"status": "error", "message": "The uploaded file contains invalid image data"},
        )
