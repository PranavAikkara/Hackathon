# 🌍 OmniSpatial

**Cloud-Native Geospatial Reasoning Engine**

> Moving away from legacy server-heavy GIS (PostGIS/GeoServer) toward a Cloud-Native Data Lakehouse.

---

## 🎯 Core Principles

| Principle | Implementation |
|-----------|---------------|
| **Zero-Download** | HTTP Range Requests stream only required bytes |
| **Cloud-Native Formats** | COG for rasters, GeoParquet for vectors |
| **The Engine** | DuckDB with `spatial` + `httpfs` extensions |
| **Deterministic Discovery** | STAC-on-Parquet (`master_spatial_index.parquet`) |
| **Stateless Processing** | Calculations happen in-process, return only results |

---

## 📁 Project Structure

```
omnispatial/
├── ingest_cog.py              # COG ingestion pipeline
├── requirements.txt           # Python dependencies
├── demo/
│   ├── s3_comparison.py                 # Elevation query comparison
│   ├── volume_comparison.py             # Volume calculation comparison
│   └── s3_polygon_query.py              # Complex polygon queries
├── tools/
│   └── volume_tool.py                   # Production volume calculator
├── docs/
│   └── HOW_IT_WORKS.md                  # Technical deep-dive
└── README.md
```

---

## 🚀 Quick Start

### 1. Install Dependencies

```bash
# GDAL is required (install via conda or system package manager)
conda install -c conda-forge gdal

# Python dependencies
pip install -r requirements.txt
```

### 2. Ingest GeoTIFFs to COG

```bash
# Convert TIFFs and create spatial index
python ingest_cog.py \
    --input ./raw_data \
    --output ./processed \
    --s3-prefix s3://your-bucket/cog

# Output:
#   ./processed/
#   ├── dem_cog.tif              # Cloud Optimized GeoTIFF
#   ├── dem_stac.json            # STAC Item metadata
#   └── master_spatial_index.parquet  # GeoParquet index
```

### 3. Run the Demo

```bash
cd demo

# Compare legacy vs cloud-native performance
python compare_approaches.py \
    --file ../processed/dem_cog.tif \
    --bbox "77.5,12.9,77.6,13.0"
```

**Expected Output (Volume Calculation):**
```
┌────────────────────────────────────────────────────────────────┐
│                    Normal TIFF          COG                    │
├────────────────────────────────────────────────────────────────┤
│  Mask + Read:      41.046s          9.273s              │
│  Total time:       41.805s         10.501s              │
├────────────────────────────────────────────────────────────────┤
│  Volume:           53,997 m³          53,997 m³          │
│  🚀 COG is   4.0x faster than Normal TIFF                    │
└────────────────────────────────────────────────────────────────┘
```

---

## 🛠️ API Usage (For Your Application)

### Query Workflow

```python
import duckdb

# 1. DISCOVER: Find files that intersect bounding box
conn = duckdb.connect(":memory:")
conn.execute("INSTALL spatial; LOAD spatial;")

bbox = "POLYGON((77.5 12.9, 77.6 12.9, 77.6 13.0, 77.5 13.0, 77.5 12.9))"

files = conn.execute(f"""
    SELECT file_name, s3_path, local_path
    FROM 'master_spatial_index.parquet'
    WHERE ST_Intersects(geometry, ST_GeomFromText('{bbox}'))
""").fetchall()

# 2. QUERY: Read only the required bytes from COG
import rasterio

for file_name, s3_path, local_path in files:
    cog_path = local_path or s3_path  # Use s3_path for remote
    
    with rasterio.open(cog_path) as src:
        # This reads ONLY the tiles for the bbox (COG magic!)
        window = rasterio.windows.from_bounds(77.5, 12.9, 77.6, 13.0, src.transform)
        data = src.read(1, window=window)
        
        # Calculate your metric
        mean_elevation = data.mean()
        print(f"Mean elevation: {mean_elevation:.2f}m")
```

---

## 📊 Hackathon Demo Flow

1. **Show Legacy Problem**
   - Explain: Normal TIFF uses row-strips, requires sequential reads
   - Block shape: `(1, 11313)` — must read entire rows

2. **Introduce OmniSpatial**
   - Run `ingest_cog.py` to create COG
   - Explain: COG uses 512×512 tiles + overviews

3. **Run Volume Comparison**
   ```bash
   cd demo
   python volume_comparison.py
   ```
   - **Result: 4× faster** (41.8s → 10.5s)
   - **Identical output**: Volume = 53,997 m³

4. **Key Insight**
   - Same data, same calculation, just smarter format
   - HTTP Range Requests fetch only needed tiles

---

## 🏗️ Architecture

```
┌───────────────────────────────────────────────────────────────┐
│                      Your Application                         │
│           (Volume Tool, Elevation Tool, NDVI, etc.)           │
└───────────────────────────────┬───────────────────────────────┘
                                │ BBox + Query
                                ▼
┌───────────────────────────────────────────────────────────────┐
│                         DuckDB Engine                          │
│         LOAD spatial; LOAD httpfs; SET s3_region='...'        │
└───────────────────────────────┬───────────────────────────────┘
                                │ ST_Intersects(geometry, bbox)
                                ▼
┌───────────────────────────────────────────────────────────────┐
│               master_spatial_index.parquet                     │
│         (STAC-on-Parquet: file paths, bboxes, metadata)        │
└───────────────────────────────┬───────────────────────────────┘
                                │ Returns: s3_path(s)
                                ▼
┌───────────────────────────────────────────────────────────────┐
│                    COG on S3 / HTTP                            │
│         HTTP Range Request → Only fetch needed tiles           │
└───────────────────────────────────────────────────────────────┘
```

---

## 📝 License

MIT License - Built for hackathon demonstration.
