# **OmniSpatial: Unified Ingestion & Reasoning Engine**

## **High-Level Design (HLD)**

### **1\. System Overview**

OmniSpatial replaces the traditional "Data Swamp" (GeoServer/PostGIS silos) with a **Spatial Data Lakehouse**. It uses an automated pipeline to convert raw geospatial uploads into cloud-native formats (GeoParquet/COG) while indexing them in a STAC Catalog and Knowledge Graph for deterministic AI reasoning.

### **2\. The Ingestion Vortex (The "Front Door")**

This flow handles the transition from **Raw Files** to **Queryable Intelligence**.

| Stage | Process | Technology | Output/Impact |
| :---- | :---- | :---- | :---- |
| **A. Reception** | Multi-format Upload | S3 / FastAPI | Accepts .shp, .geojson, .tiff, .kml, .csv. |
| **B. Inspection** | Structural Probing | GDAL / Fiona | Extracts CRS, Bounds, and Raw Schema without full file load. |
| **C. Semantic Mapping** | Canonicalization | Gemini 2.5 Flash | Maps ambiguous columns (e.g., attr\_1) to standard terms. |
| **D. Transformation** | Physical Optimization | PyArrow / GDAL | Converts to **GeoParquet** (Vector) or **COG** (Raster). |
| **E. Indexing** | Spatial Hashing | Hilbert Curve / S2 | Physically sorts data for 10x faster spatial joins. |
| **F. Registration** | Cataloging | STAC / Neo4j | Writes the "Source of Truth" to the Catalog and Knowledge Graph. |

### **3\. Data Flow Architecture**
```mermaid
graph TD  
    %% Input Layer  
    User((User/Pipeline)) \--\>|Upload: TIFF, SHP, KML| Ingest\[Ingestion Vortex\]

    %% Ingestion Vortex Internal  
    subgraph Vortex \[The Ingestion Vortex\]  
        direction TB  
        Inspect\[Inspector: Get Bounds/CRS\]  
        Mapping\[LLM: Map Columns to Business Logic\]  
        Convert\[Convert: GeoParquet / COG\]  
        Sort\[Sort: Hilbert/Spatial Indexing\]  
    end  
      
    Ingest \--\> Inspect  
    Inspect \--\> Mapping  
    Mapping \--\> Convert  
    Convert \--\> Sort

    %% Storage Layer  
    Sort \--\>|Vector| S3\_Parquet\[(S3: GeoParquet)\]  
    Sort \--\>|Raster| S3\_COG\[(S3: COG)\]  
      
    %% Metadata Layer  
    Mapping \--\>|Schema JSON| STAC\[STAC Catalog\]  
    Mapping \--\>|Relationships| KG\[(Neo4j Knowledge Graph)\]

    %% Reasoning Layer  
    Agent\[LangGraph Agent\] \--\>|Search API| STAC  
    Agent \--\>|Logic Query| KG  
    Agent \--\>|Spatial SQL| DuckDB\[DuckDB Engine\]  
      
    DuckDB \--\>|Selective Read| S3\_Parquet  
    DuckDB \--\>|Partial Pixels| S3\_COG  
      
    %% Output  
    DuckDB \--\>|JSON Result| Map\[Mapbox Frontend\]
```
### **4\. Key Implementation Strategies**

#### **A. The "Columnar Pruning" Strategy**

* **Vector:** By using **GeoParquet**, the Agent can request SELECT population FROM table WHERE ST\_Intersects(...). DuckDB will only download the bytes for the 'population' and 'geometry' columns, ignoring the rest of the file.  
* **Raster:** By using **COG**, the frontend uses HTTP Range Requests to fetch only the specific tile/pixels needed for the current zoom level.

#### **B. Deterministic Discovery (No Hallucinations)**

* The LLM never "guesses" a table name. It uses a **STAC Search Tool**.  
* **Input:** "Find me forest cover in Tamil Nadu."  
* **Tool Call:** search\_stac(tags=\['forest'\], location='Tamil Nadu')  
* **Return:** {path: 's3://...', columns: {'lc\_code': 'land\_cover\_type'}}  
* **Execution:** The Agent writes SQL using the *mapped* column names provided by the tool, not its internal memory.

#### **C. The "Success Receipt"**

Upon completion of ingestion, the system generates a **Data Passport**:

* **Validation:** Geometry health check (self-intersection fixes).  
* **Mapping Confirmation:** "I mapped cat\_7 to Vegetation\_Density. Is this correct?"  
* **Access Point:** The specific STAC ID for future queries.

### **5\. Tech Stack Summary**

* **Storage:** AWS S3 (Data Lakehouse).  
* **Formats:** GeoParquet, Cloud Optimized GeoTIFF (COG).  
* **Metadata:** STAC (SpatioTemporal Asset Catalog).  
* **Reasoning:** LangGraph (Orchestration), Neo4j (Business Logic).  
* **Compute:** DuckDB \+ Spatial Extension (Serverless Spatial SQL).  
* **Validation:** SQLGlot (AST parsing to prevent SQL injection/hallucination).