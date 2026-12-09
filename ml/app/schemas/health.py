from pydantic import BaseModel
from typing import Literal


class ServiceInfoResponse(BaseModel):
    status: str
    service: str
    version: str


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


class ReadinessResponse(BaseModel):
    status: Literal["ready", "degraded", "not_ready"]
    service_alive: bool
    inference_ready: bool
    checkpoint_status: Literal["loaded", "unconfigured", "unavailable"]
    label_mappings_status: Literal[
        "available", "partial", "unavailable", "unverified"
    ]
    unmapped_tag_fields: list[str]
    message: str | None = None
