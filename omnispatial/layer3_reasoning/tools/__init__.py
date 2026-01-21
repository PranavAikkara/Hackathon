"""
Layer 3: Intelligent Reasoning - LangGraph Agent Tools

Tools for the LangGraph agent to interact with STAC, Knowledge Graph, and DuckDB.
"""

import json
from typing import Any, Optional

from langchain_core.tools import tool
from rich.console import Console

console = Console()


# Import at function level to avoid circular imports
def _get_stac_manager():
    from layer2_discovery.stac_catalog import STACCatalogManager
    return STACCatalogManager()


def _get_kg_manager():
    from layer2_discovery.knowledge_graph import KnowledgeGraphManager
    return KnowledgeGraphManager()


def _get_duckdb_engine():
    from layer3_reasoning.duckdb_engine import DuckDBSpatialEngine
    return DuckDBSpatialEngine()


def _get_sql_validator():
    from layer3_reasoning.sql_validator import SQLValidator
    return SQLValidator()


@tool
def search_stac(
    query: str,
    bbox: Optional[str] = None,
    datetime_range: Optional[str] = None,
    collection: Optional[str] = None,
) -> str:
    """
    Search the STAC catalog for datasets matching the query.
    
    Use this tool to find relevant datasets before querying them.
    Returns dataset metadata including file paths and column schemas.
    
    Args:
        query: Natural language description of what you're looking for
        bbox: Bounding box as "minx,miny,maxx,maxy" (optional)
        datetime_range: Date range as "YYYY-MM-DD/YYYY-MM-DD" (optional)
        collection: Collection ID to search in (optional)
    
    Returns:
        JSON string with matching datasets and their schemas
    """
    try:
        manager = _get_stac_manager()
        
        bbox_list = None
        if bbox:
            bbox_list = [float(x) for x in bbox.split(",")]
        
        collections = [collection] if collection else None
        
        items = manager.search(
            bbox=bbox_list,
            datetime_range=datetime_range,
            collections=collections,
            limit=10,
        )
        
        if not items:
            return json.dumps({
                "status": "no_results",
                "message": "No datasets found matching the search criteria"
            })
        
        results = []
        for item in items:
            data_asset = item.assets.get("data")
            result = {
                "id": item.id,
                "title": item.properties.get("title"),
                "bbox": item.bbox,
                "crs": item.properties.get("crs"),
                "file_format": item.properties.get("file_format"),
            }
            
            if data_asset:
                result["asset_href"] = data_asset.href
                result["asset_type"] = data_asset.media_type
            
            if "table:columns" in item.properties:
                result["columns"] = item.properties["table:columns"]
            
            results.append(result)
        
        return json.dumps({
            "status": "success",
            "count": len(results),
            "datasets": results,
        }, indent=2)
        
    except Exception as e:
        return json.dumps({
            "status": "error",
            "message": str(e)
        })


@tool
def query_knowledge_graph(
    region: Optional[str] = None,
    dataset_id: Optional[str] = None,
    cypher: Optional[str] = None,
) -> str:
    """
    Query the Knowledge Graph for context about regions, datasets, and policies.
    
    Use this to understand:
    - Which datasets cover a specific region
    - What policies govern a region
    - Relationships between datasets and administrative areas
    
    Args:
        region: Name of a region to find datasets and policies for
        dataset_id: STAC ID of a dataset to get full context for
        cypher: Custom Cypher query (advanced use only)
    
    Returns:
        JSON string with knowledge graph results
    """
    try:
        manager = _get_kg_manager()
        
        if not manager.verify_connection():
            return json.dumps({
                "status": "error",
                "message": "Could not connect to Knowledge Graph"
            })
        
        result = {}
        
        if region:
            datasets = manager.find_datasets_for_region(region)
            result["datasets_in_region"] = datasets
        
        if dataset_id:
            context = manager.get_dataset_context(dataset_id)
            result["dataset_context"] = context
        
        if cypher:
            query_results = manager.query_cypher(cypher)
            result["cypher_results"] = query_results
        
        if not result:
            stats = manager.get_stats()
            result["stats"] = stats
        
        manager.close()
        
        return json.dumps({
            "status": "success",
            "data": result,
        }, indent=2, default=str)
        
    except Exception as e:
        return json.dumps({
            "status": "error",
            "message": str(e)
        })


@tool
def validate_sql(
    sql: str,
    schema: Optional[str] = None,
) -> str:
    """
    Validate a SQL query for syntax correctness and schema compliance.
    
    ALWAYS use this tool to validate SQL before executing it.
    This prevents errors and ensures the query will work.
    
    Args:
        sql: The SQL query to validate
        schema: JSON string of column schema (optional, for column validation)
    
    Returns:
        JSON string with validation result
    """
    try:
        validator = _get_sql_validator()
        
        known_schema = None
        if schema:
            schema_data = json.loads(schema)
            if isinstance(schema_data, list):
                known_schema = {"data": [col["name"] for col in schema_data]}
            elif isinstance(schema_data, dict):
                known_schema = schema_data
        
        result = validator.validate(sql, known_schema)
        
        return json.dumps({
            "is_valid": result.is_valid,
            "normalized_sql": result.normalized_sql,
            "errors": result.errors,
            "warnings": result.warnings,
            "columns_used": result.columns,
        }, indent=2)
        
    except Exception as e:
        return json.dumps({
            "is_valid": False,
            "errors": [str(e)]
        })


@tool
def execute_spatial_query(
    sql: str,
    output_format: str = "json",
) -> str:
    """
    Execute a validated spatial SQL query against GeoParquet data.
    
    IMPORTANT: Only use this after validating the SQL with validate_sql tool.
    The SQL should reference GeoParquet files using read_parquet('path').
    
    Args:
        sql: The validated SQL query to execute
        output_format: Output format - "json" or "geojson"
    
    Returns:
        Query results in the specified format
    """
    try:
        engine = _get_duckdb_engine()
        
        results = engine.execute(sql)
        
        if output_format == "geojson":
            output = engine.to_geojson(results)
        else:
            output = {
                "status": "success",
                "row_count": len(results),
                "data": results[:100],  # Limit to 100 rows in output
            }
        
        engine.close()
        
        return json.dumps(output, indent=2, default=str)
        
    except Exception as e:
        return json.dumps({
            "status": "error",
            "message": str(e)
        })


@tool
def generate_sql(
    intent: str,
    dataset_path: str,
    columns: str,
    filters: Optional[str] = None,
    spatial_filter: Optional[str] = None,
) -> str:
    """
    Generate a SQL query based on the user's intent and dataset schema.
    
    Use this to construct proper SQL using the exact column names from STAC.
    
    Args:
        intent: What the user wants to query (e.g., "agricultural land over 5 hectares")
        dataset_path: Path to the GeoParquet file from STAC
        columns: JSON string of available columns from STAC schema
        filters: Optional attribute filters (e.g., "land_use_type = 'Agriculture'")
        spatial_filter: Optional spatial filter as WKT or bbox
    
    Returns:
        Generated SQL query
    """
    try:
        columns_list = json.loads(columns)
        column_names = [col["name"] if isinstance(col, dict) else col for col in columns_list]
        
        # Build SELECT clause
        select_cols = ", ".join(column_names[:10])  # Limit columns
        
        # Build SQL
        sql = f"SELECT {select_cols} FROM read_parquet('{dataset_path}')"
        
        where_parts = []
        
        if filters:
            where_parts.append(filters)
        
        if spatial_filter:
            if spatial_filter.startswith("POLYGON") or spatial_filter.startswith("POINT"):
                where_parts.append(
                    f"ST_Intersects(geometry, ST_GeomFromText('{spatial_filter}'))"
                )
            elif "," in spatial_filter:  # bbox
                coords = [float(x) for x in spatial_filter.split(",")]
                if len(coords) == 4:
                    minx, miny, maxx, maxy = coords
                    bbox_wkt = f"POLYGON(({minx} {miny}, {maxx} {miny}, {maxx} {maxy}, {minx} {maxy}, {minx} {miny}))"
                    where_parts.append(
                        f"ST_Intersects(geometry, ST_GeomFromText('{bbox_wkt}'))"
                    )
        
        if where_parts:
            sql += " WHERE " + " AND ".join(where_parts)
        
        sql += " LIMIT 100"
        
        return json.dumps({
            "status": "success",
            "sql": sql,
            "columns_available": column_names,
        }, indent=2)
        
    except Exception as e:
        return json.dumps({
            "status": "error",
            "message": str(e)
        })


# List of all tools for the agent
AGENT_TOOLS = [
    search_stac,
    query_knowledge_graph,
    validate_sql,
    execute_spatial_query,
    generate_sql,
]
