# OmniSpatial: How It Works

## The Problem We're Solving

When a user draws a bounding box on a map and requests elevation data, the backend needs to read a GeoTIFF file from S3. Traditional approaches are **slow and wasteful**.

---

## ❌ Legacy Flow (Normal TIFF)

```
┌──────────────┐     ┌─────────────────────────────────────────────────┐
│   Frontend   │     │                    S3 Bucket                    │
│              │     │  ┌─────────────────────────────────────────┐    │
│  User draws  │     │  │         Normal TIFF (747 MB)            │    │
│  bounding    │────▶│  │  ┌─────────────────────────────────────┐│    │
│  box         │     │  │  │ Row 1 ████████████████████████████ ││    │
│              │     │  │  │ Row 2 ████████████████████████████ ││    │
└──────────────┘     │  │  │ Row 3 ████████████████████████████ ││    │
                     │  │  │ ...   ████████████████████████████ ││    │
                     │  │  │ Row N ████████████████████████████ ││    │
                     │  │  └─────────────────────────────────────┘│    │
                     │  └─────────────────────────────────────────┘    │
                     └─────────────────────────────────────────────────┘
                                          │
                                          │  Must read ENTIRE ROWS
                                          │  to get small region
                                          ▼
                     ┌─────────────────────────────────────────────────┐
                     │                   Backend                        │
                     │                                                  │
                     │  1. Open file (reads header)                     │
                     │  2. Request window → S3 returns FULL ROWS        │
                     │  3. Download ~200MB to extract 4MB of pixels     │
                     │  4. Calculate elevation stats                    │
                     │                                                  │
                     │  ⏱️ Time: 12.27 seconds                          │
                     │  📦 Data: ~200 MB transferred                    │
                     └─────────────────────────────────────────────────┘
```

### Why It's Slow

1. **Strip-based storage**: Data stored row-by-row `(1, 11313)` blocks
2. **No spatial indexing**: Can't jump to specific regions
3. **No overviews**: Must read full resolution even for thumbnails
4. **Wasted bandwidth**: Downloads entire rows to extract small portion

---

## ✅ Cloud-Native Flow (COG)

```
┌──────────────┐     ┌─────────────────────────────────────────────────┐
│   Frontend   │     │                    S3 Bucket                    │
│              │     │  ┌─────────────────────────────────────────┐    │
│  User draws  │     │  │      Cloud Optimized GeoTIFF (COG)      │    │
│  bounding    │────▶│  │  ┌───┬───┬───┬───┬───┬───┬───┬───┐     │    │
│  box         │     │  │  │512│512│512│512│512│512│512│512│     │    │
│              │     │  │  ├───┼───┼───┼───┼───┼───┼───┼───┤     │    │
└──────────────┘     │  │  │512│512│░░░│░░░│512│512│512│512│     │    │
                     │  │  ├───┼───┼░░░┼░░░┼───┼───┼───┼───┤     │    │
                     │  │  │512│512│░░░│░░░│512│512│512│512│     │    │
                     │  │  ├───┼───┼───┼───┼───┼───┼───┼───┤     │    │
                     │  │  │512│512│512│512│512│512│512│512│     │    │
                     │  │  └───┴───┴───┴───┴───┴───┴───┴───┘     │    │
                     │  │         ░░░ = Requested tiles only      │    │
                     │  └─────────────────────────────────────────┘    │
                     └─────────────────────────────────────────────────┘
                                          │
                                          │  HTTP Range Request
                                          │  fetches ONLY needed tiles
                                          ▼
                     ┌─────────────────────────────────────────────────┐
                     │                   Backend                        │
                     │                                                  │
                     │  1. Open file (reads only header + tile index)   │
                     │  2. Identify tiles that intersect bounding box   │
                     │  3. HTTP Range Request: bytes 1024-5120, etc.    │
                     │  4. Download only 4 tiles (~4 MB)                │
                     │  5. Calculate elevation stats                    │
                     │                                                  │
                     │  ⏱️ Time: 1.75 seconds                           │
                     │  📦 Data: ~4 MB transferred                      │
                     └─────────────────────────────────────────────────┘
```

### Why It's Fast

1. **Tile-based storage**: Data stored in `(512, 512)` blocks
2. **Internal index**: Header contains byte offsets for each tile
3. **HTTP Range Requests**: `GET /file.tif Range: bytes=1024-5120`
4. **Overviews built-in**: Pre-computed pyramids for zoom levels
5. **Zero waste**: Only fetch exactly what you need

---

## 📊 Benchmark Results

### Elevation Query (Small BBox)

| Aspect | Normal TIFF | COG |
|--------|-------------|-----|
| **Storage** | Row strips `(1, width)` | 512×512 tiles |
| **Overviews** | None | 5 pyramid levels |
| **Read time** | **11.77s** | **1.15s** |
| **Speedup** | — | **7× faster** |

### Volume Calculation (Complex Polygon)

| Metric | Normal TIFF | COG |
|--------|-------------|-----|
| **Mask + Read** | 41.05s | 9.27s |
| **Total time** | **41.81s** | **10.50s** |
| **Volume** | 53,997 m³ | 53,997 m³ |
| **Speedup** | — | **4× faster** |

---

## 🔧 Technical Details

### HTTP Range Request (The Magic)

```http
GET /bucket/file_cog.tif HTTP/1.1
Host: s3.amazonaws.com
Range: bytes=1048576-2097152

HTTP/1.1 206 Partial Content
Content-Range: bytes 1048576-2097152/221102394
Content-Length: 1048576
```

S3 returns **only the requested bytes** — no need to download the full file!

### COG Structure

```
┌────────────────────────────────────────┐
│  Header + Tile Index (first 16KB)      │  ← Read once on open
├────────────────────────────────────────┤
│  Overview Level 5 (1/32 resolution)    │  ← For zoom out
│  Overview Level 4 (1/16 resolution)    │
│  Overview Level 3 (1/8 resolution)     │
│  Overview Level 2 (1/4 resolution)     │
│  Overview Level 1 (1/2 resolution)     │
├────────────────────────────────────────┤
│  Full Resolution Tiles                 │  ← For zoom in
│  Tile[0,0] Tile[0,1] Tile[0,2] ...     │
│  Tile[1,0] Tile[1,1] Tile[1,2] ...     │
│  ...                                    │
└────────────────────────────────────────┘
```

---

## 🏗️ Full Architecture

```
┌────────────────────────────────────────────────────────────────┐
│                         User Interface                          │
│                    (Draw bounding box on map)                   │
└───────────────────────────┬────────────────────────────────────┘
                            │ bbox + query type (elevation, NDVI)
                            ▼
┌────────────────────────────────────────────────────────────────┐
│                        OmniSpatial API                          │
│                                                                 │
│  1. Query spatial index (GeoParquet) to find matching files     │
│  2. For each COG file:                                          │
│     - Open with rasterio (reads header only)                    │
│     - Calculate window from bbox                                │
│     - Read tiles via HTTP Range Requests                        │
│  3. Compute result (elevation stats, NDVI, volume)              │
│  4. Return JSON response                                        │
└───────────────────────────┬────────────────────────────────────┘
                            │
           ┌────────────────┴────────────────┐
           ▼                                 ▼
┌─────────────────────┐         ┌─────────────────────────────────┐
│  master_spatial_    │         │           S3 Bucket              │
│  index.parquet      │         │                                  │
│                     │         │  ┌─────────────────────────────┐ │
│  file_name          │         │  │     COG Files               │ │
│  s3_path            │         │  │     (Tiled, Overviews)      │ │
│  geometry           │         │  └─────────────────────────────┘ │
│  bbox               │         │                                  │
│  min_elevation      │         │  Only requested bytes are        │
│  max_elevation      │         │  transferred via Range Requests  │
└─────────────────────┘         └─────────────────────────────────┘
```

---

## 💡 Key Takeaways

1. **COG is just a TIFF** — same format, better organization
2. **No server needed** — read directly from S3
3. **HTTP Range Requests** — the secret sauce for efficiency
4. **4-7× faster** — elevation queries 7×, volume calculations 4× faster
5. **Identical results** — same volume (53,997 m³), same area, bit-for-bit
6. **Scales to petabytes** — no infrastructure changes needed
