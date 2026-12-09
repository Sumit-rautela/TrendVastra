from pydantic import BaseModel


class VisualSearchMatch(BaseModel):
    product_id: int
    similarity: float
    rank: int


class VisualSearchResponse(BaseModel):
    model_version: str
    index_version: str
    results: list[VisualSearchMatch]
