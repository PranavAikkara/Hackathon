"""
Layer 4: Interface & Action - FastAPI Application

REST API endpoints for the OmniSpatial platform.
"""

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .schemas import (
    DatasetResponse,
    HealthResponse,
    IngestRequest,
    IngestResponse,
    QueryRequest,
    QueryResponse,
    SearchRequest,
    SearchResponse,
    SQLRequest,
    SQLResponse,
    StatsResponse,
)

# Create FastAPI app
app = FastAPI(
    title="OmniSpatial API",
    description="Unified Spatial Reasoning Engine - REST API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ===== Health & Info =====

@app.get("/", response_model=HealthResponse)
async def root():
    """Root endpoint - health check."""
    return HealthResponse(
        status="healthy",
        version="0.1.0",
        timestamp=datetime.now(timezone.utc),
    )


@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    return HealthResponse(
        status="healthy",
        version="0.1.0",
        timestamp=datetime.now(timezone.utc),
    )


@app.get("/stats", response_model=StatsResponse)
async def get_stats():
    """Get system statistics."""
    try:
        from layer2_discovery import STACCatalogManager, KnowledgeGraphManager
        
        # STAC stats
        stac = STACCatalogManager()
        items = stac.list_items()
        
        # KG stats
        kg_stats = {"datasets": 0, "regions": 0, "policies": 0}
        try:
            kg = KnowledgeGraphManager()
            if kg.verify_connection():
                kg_stats = kg.get_stats()
            kg.close()
        except Exception:
            pass
        
        return StatsResponse(
            stac_items=len(items),
            collections=len(list(stac.catalog.get_children())),
            kg_datasets=kg_stats.get("datasets", 0),
            kg_regions=kg_stats.get("regions", 0),
            kg_policies=kg_stats.get("policies", 0),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ===== Ingestion =====

@app.post("/ingest", response_model=IngestResponse)
async def ingest_file(
    file: UploadFile = File(...),
    collection_id: str = Query(default="datasets"),
    skip_llm: bool = Query(default=False),
):
    """
    Ingest a geospatial file through the Ingestion Vortex.
    
    Accepts: .shp, .geojson, .tiff, .kml, .csv, .gpkg
    """
    try:
        from layer1_data import receive_file, inspect_file, transform_file
        from layer1_data.indexing import apply_spatial_indexing
        from layer1_data.semantic_mapping import map_columns_with_llm
        from layer2_discovery import STACCatalogManager
        
        # Save uploaded file temporarily
        temp_dir = Path(tempfile.mkdtemp())
        temp_file = temp_dir / file.filename
        
        with open(temp_file, "wb") as f:
            content = await file.read()
            f.write(content)
        
        # Receive file
        reception_result = receive_file(temp_file, upload_to_staging=True)
        
        # Inspect file
        metadata = inspect_file(temp_file)
        
        # Semantic mapping (if not skipped)
        if not skip_llm and metadata.columns:
            try:
                mapping_result = map_columns_with_llm(metadata)
            except Exception:
                pass  # Continue without mapping
        
        # Transform to cloud-native format
        output_dir = temp_dir / "output"
        output_dir.mkdir()
        transformed_path, transformed_metadata = transform_file(temp_file, output_dir)
        
        # Apply spatial indexing (for vector data)
        if transformed_path.suffix == ".parquet":
            apply_spatial_indexing(transformed_path)
        
        # Register in STAC
        stac = STACCatalogManager()
        item = stac.create_item_from_metadata(
            metadata=transformed_metadata.to_dict(),
            asset_href=str(transformed_path),
            collection_id=collection_id,
        )
        stac.save_catalog()
        
        return IngestResponse(
            status="success",
            item_id=item.id,
            asset_url=str(transformed_path),
            metadata=transformed_metadata.to_dict(),
        )
        
    except Exception as e:
        return IngestResponse(
            status="error",
            error=str(e),
        )


# ===== STAC Search =====

@app.post("/search", response_model=SearchResponse)
async def search_catalog(request: SearchRequest):
    """Search the STAC catalog for datasets."""
    try:
        from layer2_discovery import STACCatalogManager
        
        stac = STACCatalogManager()
        items = stac.search(
            bbox=request.bbox,
            datetime_range=request.datetime_range,
            collections=[request.collection] if request.collection else None,
            properties=request.properties,
            limit=request.limit,
        )
        
        # Convert items to dict
        item_dicts = []
        for item in items:
            data_asset = item.assets.get("data")
            item_dict = {
                "id": item.id,
                "title": item.properties.get("title"),
                "bbox": item.bbox,
                "datetime": str(item.datetime),
                "properties": item.properties,
            }
            if data_asset:
                item_dict["asset_href"] = data_asset.href
            if "table:columns" in item.properties:
                item_dict["columns"] = item.properties["table:columns"]
            item_dicts.append(item_dict)
        
        return SearchResponse(
            status="success",
            count=len(item_dicts),
            items=item_dicts,
        )
        
    except Exception as e:
        return SearchResponse(
            status="error",
            error=str(e),
        )


@app.get("/datasets/{item_id}", response_model=DatasetResponse)
async def get_dataset(item_id: str):
    """Get details for a specific dataset."""
    try:
        from layer2_discovery import STACCatalogManager
        
        stac = STACCatalogManager()
        item = stac.get_item(item_id)
        
        if not item:
            raise HTTPException(status_code=404, detail=f"Dataset not found: {item_id}")
        
        return DatasetResponse(
            id=item.id,
            title=item.properties.get("title"),
            bbox=item.bbox,
            datetime=str(item.datetime),
            properties=item.properties,
            assets={k: {"href": v.href, "type": v.media_type} for k, v in item.assets.items()},
            schema=item.properties.get("table:columns"),
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ===== Natural Language Query =====

@app.post("/query", response_model=QueryResponse)
async def natural_language_query(request: QueryRequest):
    """
    Process a natural language spatial query.
    
    Uses the LangGraph agent to:
    1. Search STAC for relevant datasets
    2. Generate and validate SQL
    3. Execute query with DuckDB
    4. Return formatted results
    """
    try:
        from layer3_reasoning import create_agent
        
        agent = create_agent()
        result = agent.query(request.query)
        
        return QueryResponse(
            status=result.get("status", "success"),
            response=result.get("response"),
            data=result.get("data"),
            sql_executed=result.get("sql"),
            row_count=len(result.get("data", [])) if isinstance(result.get("data"), list) else None,
        )
        
    except Exception as e:
        return QueryResponse(
            status="error",
            error=str(e),
        )


# ===== SQL Execution =====

@app.post("/sql", response_model=SQLResponse)
async def execute_sql(request: SQLRequest):
    """
    Execute or validate a SQL query.
    
    Set validate_only=true to only validate without execution.
    """
    try:
        from layer3_reasoning import DuckDBSpatialEngine, SQLValidator
        
        # Validate first
        validator = SQLValidator()
        validation = validator.validate(request.sql)
        
        if not validation.is_valid:
            return SQLResponse(
                status="validation_failed",
                is_valid=False,
                validation_errors=validation.errors,
            )
        
        if request.validate_only:
            return SQLResponse(
                status="valid",
                is_valid=True,
            )
        
        # Execute query
        engine = DuckDBSpatialEngine()
        results = engine.execute(request.sql)
        
        if request.output_format == "geojson":
            data = engine.to_geojson(results)
        else:
            data = results
        
        engine.close()
        
        return SQLResponse(
            status="success",
            is_valid=True,
            data=data,
            row_count=len(results),
        )
        
    except Exception as e:
        return SQLResponse(
            status="error",
            error=str(e),
        )


# ===== Layer 4 Package Init =====
