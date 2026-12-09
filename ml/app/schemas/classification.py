from pydantic import BaseModel, Field


class CategoryPrediction(BaseModel):
    label: str
    confidence: float = Field(ge=0.0, le=1.0)


class AttributePrediction(BaseModel):
    label: str
    confidence: float = Field(ge=0.0, le=1.0)


class TrendVastraTags(BaseModel):
    gender: str | None = None
    color: str | None = None
    style: str | None = None
    category: str | None = None


class ClassificationResponse(BaseModel):
    model_version: str
    category: CategoryPrediction
    top_categories: list[CategoryPrediction]
    attributes: list[AttributePrediction]
    all_attributes: list[AttributePrediction] | None = None
    trendvastra_tags: TrendVastraTags
    warnings: list[str]
