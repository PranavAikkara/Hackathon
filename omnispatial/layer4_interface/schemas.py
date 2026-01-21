"""
Layer 4: Interface & Action - Pydantic Schemas

Request and response models for the FastAPI endpoints.
"""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


# ===== Request Models =====

class IngestRequest(BaseModel):
    """Request model for file ingestion."""
    file_url: Optional[str] = Field(None, description="URL to file for ingestion")
    collection_id: str = Field(default="datasets", description="STAC collection ID")
    skip_llm: bool = Field(default=False, description="Skip LLM semantic mapping")


class QueryRequest(BaseModel):
    """Request model for natural language queries."""
    query: str = Field(..., description="Natural language spatial query")
    output_format: str = Field(default="json", description="Output format: json or geojson")


class SearchRequest(BaseModel):
    """Request model for STAC search."""
    bbox: Optional[list[float]] = Field(None, description="Bounding box [minx, miny, maxx, maxy]")
    datetime_range: Optional[str] = Field(None, description="Date range: YYYY-MM-DD/YYYY-MM-DD")
    collection: Optional[str] = Field(None, description="Collection ID to search in")
    properties: Optional[dict] = Field(None, description="Property filters")
    limit: int = Field(default=100, description="Maximum results")


class SQLRequest(BaseModel):
    """Request model for SQL execution."""
    sql: str = Field(..., description="SQL query to execute")
    validate_only: bool = Field(default=False, description="Only validate, don't execute")
    output_format: str = Field(default="json", description="Output format: json or geojson")


# ===== Response Models =====

class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    version: str
    timestamp: datetime


class IngestResponse(BaseModel):
    """Response from file ingestion."""
    status: str
    item_id: Optional[str] = None
    stac_url: Optional[str] = None
    asset_url: Optional[str] = None
    metadata: Optional[dict] = None
    error: Optional[str] = None


class QueryResponse(BaseModel):
    """Response from natural language query."""
    status: str
    response: Optional[str] = None
    data: Optional[Any] = None
    sql_executed: Optional[str] = None
    row_count: Optional[int] = None
    error: Optional[str] = None


class SearchResponse(BaseModel):
    """Response from STAC search."""
    status: str
    count: int = 0
    items: list[dict] = []
    error: Optional[str] = None


class SQLResponse(BaseModel):
    """Response from SQL execution."""
    status: str
    is_valid: Optional[bool] = None
    validation_errors: Optional[list[str]] = None
    data: Optional[Any] = None
    row_count: Optional[int] = None
    error: Optional[str] = None


class DatasetResponse(BaseModel):
    """Response with dataset details."""
    id: str
    title: Optional[str] = None
    bbox: Optional[list[float]] = None
    datetime: Optional[str] = None
    properties: Optional[dict] = None
    assets: Optional[dict] = None
    schema: Optional[list[dict]] = None


class StatsResponse(BaseModel):
    """System statistics response."""
    stac_items: int = 0
    collections: int = 0
    kg_datasets: int = 0
    kg_regions: int = 0
    kg_policies: int = 0
