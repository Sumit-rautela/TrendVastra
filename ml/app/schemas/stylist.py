from pydantic import BaseModel, Field


class StylistTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=2000)


class StylistProduct(BaseModel):
    id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=100)
    price: float = Field(ge=0)
    gender: str
    color: str | None = None
    style: str | None = None


class StylistRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[StylistTurn] = Field(default_factory=list, max_length=16)
    products: list[StylistProduct] = Field(default_factory=list, max_length=40)
    # Selection made by the catalogue planner in Express; absent for legacy callers.
    suggested_ids: list[int] = Field(default_factory=list, max_length=8)
    intent: str | None = Field(default=None, pattern="^(outfit|items|cheaper|advice|unavailable)$")
    notes: list[str] = Field(default_factory=list, max_length=6)
    brief: str | None = Field(default=None, max_length=400)
    budget: float | None = Field(default=None, gt=0)


class StylistResponse(BaseModel):
    reply: str = Field(min_length=1, max_length=2000)
    product_ids: list[int] = Field(max_length=8)
