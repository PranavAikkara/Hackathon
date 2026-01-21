# What is STAC API's Role in OmniSpatial?

In your architecture, **STAC acts as Layer 2: the "Context & Discovery" layer** - essentially a smart catalog/librarian for all your spatial data stored in S3.

## The Problem STAC Solves

Imagine you have thousands of spatial datasets in S3:

*   500 districts' boundary files
*   Land use maps from 2010-2025
*   Satellite imagery (Sentinel, Landsat)
*   Infrastructure data (roads, buildings, utilities)
*   Climate data, elevation data, etc.

**Without STAC:** An AI agent trying to answer "Show me agricultural land in Chennai district from 2023" would have to:

1.  Guess which files might contain this data
2.  Download and inspect each file to check if it's relevant
3.  Hope the column names make sense ("ag_land" vs "agriculture" vs "crop_area"?)
4.  This is the "probabilistic AI failure" your document mentions

**With STAC:** The AI agent can precisely search a structured catalog and get exact metadata about what exists and where.

## Concrete Example: Agricultural Land Query

Let's walk through how STAC works in your system:

### Step 1: Data Ingestion & STAC Cataloging

When your team ingests a new land use dataset, you create a STAC item:

```json
{
  "type": "Feature",
  "stac_version": "1.0.0",
  "id": "chennai-landuse-2023",
  "geometry": {
    "type": "Polygon",
    "coordinates": [[[80.1, 12.9], [80.5, 12.9], [80.5, 13.2], [80.1, 13.2], [80.1, 12.9]]]
  },
  "bbox": [80.1, 12.9, 80.5, 13.2],
  "properties": {
    "datetime": "2023-01-01T00:00:00Z",
    "title": "Chennai District Land Use Classification 2023",
    "description": "Land use categories for Chennai district",
    "region": "Chennai",
    "state": "Tamil Nadu",
    "category": "land-use"
  },
  "assets": {
    "data": {
      "href": "s3://omnispatial-data/chennai/landuse_2023.parquet",
      "type": "application/vnd.apache.parquet",
      "roles": ["data"],
      "table:columns": [
        {"name": "geometry", "type": "geometry"},
        {"name": "land_use_type", "type": "string"},
        {"name": "area_sqkm", "type": "float64"},
        {"name": "survey_date", "type": "date"}
      ]
    }
  }
}
```

**Key Point:** Notice how STAC metadata includes:

*   **Spatial extent** (bbox, geometry) - where the data covers
*   **Temporal extent** (datetime) - when the data is from
*   **Schema information** (table:columns) - actual column names and types
*   **S3 location** (href) - exact file path

### Step 2: User Query

User asks: _"Show me agricultural areas in Chennai that are larger than 5 hectares from 2023 data"_

### Step 3: AI Agent Searches STAC Catalog

The LangGraph agent uses STAC API to search:

```python
# Search STAC catalog
search_params = {
    "collections": ["land-use"],
    "bbox": [80.1, 12.9, 80.5, 13.2],  # Chennai bounds
    "datetime": "2023-01-01/2023-12-31",
    "query": {
        "region": {"eq": "Chennai"},
        "category": {"eq": "land-use"}
    }
}
# STAC API returns matching items
results = stac_client.search(**search_params)
```

**STAC Returns:**

```json
{
  "features": [
    {
      "id": "chennai-landuse-2023",
      "assets": {
        "data": {
          "href": "s3://omnispatial-data/chennai/landuse_2023.parquet",
          "table:columns": [
            {"name": "geometry", "type": "geometry"},
            {"name": "land_use_type", "type": "string"},
            {"name": "area_sqkm", "type": "float64"}
          ]
        }
      }
    }
  ]
}
```

### Step 4: AI Agent Builds SQL Query

Now the agent **knows exactly**:

*   ✅ The file path: `s3://omnispatial-data/chennai/landuse_2023.parquet`
*   ✅ Column names: `land_use_type`, `area_sqkm`, `geometry`
*   ✅ Data types: `string`, `float64`, `geometry`
*   ✅ No guessing needed!

Agent generates validated SQL:

```sql
SELECT 
    geometry,
    land_use_type,
    area_sqkm
FROM read_parquet('s3://omnispatial-data/chennai/landuse_2023.parquet')
WHERE 
    land_use_type = 'Agriculture'
    AND area_sqkm > 0.05  -- 5 hectares = 0.05 sq km
```

### Step 5: SQLGlot Validation (AST)

SQLGlot parses the query and validates:

*   ✅ Column `land_use_type` exists in schema
*   ✅ Column `area_sqkm` exists and is numeric
*   ✅ Syntax is valid
*   ❌ Would reject if agent hallucinated a column name like "agriculture_area"

### Step 6: DuckDB Execution

DuckDB runs the query directly on S3:

*   Only reads the relevant row groups (columnar read)
*   Transfers maybe 2MB instead of 200MB
*   Returns results in ~2 seconds

## Why STAC Eliminates Hallucinations

**Without STAC:**

```
User: "Show agricultural land in Chennai"
AI: *guesses* "SELECT * FROM ag_data WHERE region = 'Chennai'"
Reality: Column is actually called "land_use_type" and value is "Agriculture"
Result: ❌ Query fails
```

**With STAC:**

```
User: "Show agricultural land in Chennai"
AI searches STAC → finds exact schema
AI: "SELECT * FROM landuse_2023.parquet WHERE land_use_type = 'Agriculture'"
Result: ✅ Query succeeds
```

## STAC in Your Architecture Layers

**Layer 1 (Data Foundation):**

*   Raw data stored as GeoParquet/COG in S3
*   Example: `chennai_landuse_2023.parquet`

**Layer 2 (Context & Discovery) - THIS IS STAC:**

*   STAC Catalog holds metadata about every dataset
*   Agent searches: "What datasets cover Chennai + have land use info + from 2023?"
*   STAC returns: exact file paths, schemas, spatial/temporal bounds

**Layer 3 (Intelligent Reasoning):**

*   LangGraph agent uses STAC results to build SQL
*   SQLGlot validates the SQL against STAC schema
*   DuckDB executes query

**Layer 4 (Interface):**

*   Results render on map

## Real-World STAC Search Examples

**Example 1: Temporal Query**

```python
# Find all satellite imagery over Chennai from last 6 months
stac_client.search(
    collections=["sentinel-2"],
    bbox=[80.1, 12.9, 80.5, 13.2],
    datetime="2025-07-01/2026-01-01"
)
```

**Example 2: Multi-Dataset Discovery**

```python
# Find ALL datasets covering a specific location
# (boundaries, land use, elevation, imagery)
stac_client.search(
    bbox=[80.25, 13.0, 80.35, 13.1],  # Specific neighborhood
    datetime="2023-01-01/.."  # From 2023 onwards
)
```

**Example 3: Property-Based Search**

```python
# Find high-resolution data
stac_client.search(
    collections=["satellite-imagery"],
    query={
        "gsd": {"lt": 10},  # Ground Sample Distance < 10m
        "cloud_cover": {"lt": 20}  # Less than 20% clouds
    }
)
```

## How STAC Integrates with Knowledge Graph

STAC provides the **"what and where"**, while Neo4j Knowledge Graph provides **"why and how"**:

**STAC:** "Chennai land use data exists at s3://path, has columns X, Y, Z"

**Knowledge Graph:**

*   "Agricultural land → subject to Agricultural Land Preservation Act"
*   "Chennai district → part of Tamil Nadu → governed by state policy XYZ"
*   "Land use changes → require environmental clearance if > 10 hectares"

Together they enable queries like: _"Show agricultural land in Chennai that would need environmental clearance if converted"_

## Summary

**STAC API is your intelligent data catalog that:**

1.  ✅ Eliminates AI guesswork by providing exact schemas
2.  ✅ Enables spatial/temporal search across petabytes of data
3.  ✅ Returns precise S3 paths and column information
4.  ✅ Makes the "1,000-layer limit" disappear (search catalog, not database)
5.  ✅ Reduces hallucination rate to <1% because AI knows exactly what exists

Without STAC, your AI agent is blind. With STAC, it has a precise map of every dataset, every column, every spatial extent, every time period - making deterministic spatial intelligence possible.