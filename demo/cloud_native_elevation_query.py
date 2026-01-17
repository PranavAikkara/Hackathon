"""
CLOUD-NATIVE APPROACH - The OmniSpatial Way
============================================
This demonstrates the cloud-native workflow using:
1. COG (Cloud Optimized GeoTIFF) for byte-range access
2. DuckDB for spatial index queries
3. HTTP Range Requests to read ONLY what we need

Benefits:
- Reads only the bytes needed for the query
- No file download required
- Works directly with S3/HTTP URLs
- Scales to petabytes

Usage:
    python cloud_native_elevation_query.py --index ./output/master_spatial_index.parquet --bbox "minx,miny,maxx,maxy"
    
    # Or query a specific COG directly:
    python cloud_native_elevation_query.py --cog ./output/dem_cog.tif --bbox "minx,miny,maxx,maxy"
"""

import argparse
import time
from pathlib import Path
from typing import Optional

import duckdb
import numpy as np
import rasterio
from rasterio.windows import from_bounds
from pyproj import Transformer


def discover_files_from_index(
    index_path: str,
    bbox: tuple[float, float, float, float],
) -> list[dict]:
    """
    Query the GeoParquet spatial index to find files that intersect the bbox.
    
    This is the "discovery" step - finding WHICH files we need to read.
    """
    print(f"\n[Discovery] Querying spatial index...")
    
    conn = duckdb.connect(":memory:")
    conn.execute("INSTALL spatial; LOAD spatial;")
    
    # Create WKT polygon from bbox
    minx, miny, maxx, maxy = bbox
    bbox_wkt = f"POLYGON(({minx} {miny}, {maxx} {miny}, {maxx} {maxy}, {minx} {maxy}, {minx} {miny}))"
    
    query = f"""
        SELECT 
            file_name,
            s3_path,
            local_path,
            bbox,
            min_elevation,
            max_elevation
        FROM '{index_path}'
        WHERE ST_Intersects(geometry, ST_GeomFromText('{bbox_wkt}'))
    """
    
    result = conn.execute(query).fetchall()
    columns = ["file_name", "s3_path", "local_path", "bbox", "min_elevation", "max_elevation"]
    
    files = [dict(zip(columns, row)) for row in result]
    print(f"[Discovery] Found {len(files)} file(s) intersecting query bbox")
    
    conn.close()
    return files


def query_elevation_cloud_native(
    cog_path: str,
    bbox: tuple[float, float, float, float],  # (minx, miny, maxx, maxy) in WGS84
    is_remote: bool = False,
) -> dict:
    """
    CLOUD-NATIVE APPROACH: Read only the required bytes from COG.
    
    When the COG is on S3/HTTP, rasterio uses HTTP Range Requests
    to fetch only the specific tiles needed for the window.
    """
    start_time = time.time()
    
    # For local files, get file size; for remote, we don't know until we query
    if not is_remote and Path(cog_path).exists():
        file_size = Path(cog_path).stat().st_size / (1024 * 1024)
    else:
        file_size = None
    
    print(f"\n{'='*60}")
    print(f"CLOUD-NATIVE Elevation Query (COG + Byte-Range)")
    print(f"{'='*60}")
    print(f"COG: {cog_path}")
    print(f"Query BBox: {bbox}")
    print(f"{'='*60}\n")
    
    # Configure rasterio for cloud-optimized access
    # GDAL_DISABLE_READDIR_ON_OPEN prevents listing the directory
    # CPL_VSIL_CURL_ALLOWED_EXTENSIONS limits what files are accessed
    env_options = {
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.tiff,.TIF,.TIFF",
        "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
    }
    
    bytes_read = 0
    
    with rasterio.Env(**env_options):
        # Step 1: Open COG (reads only header/index, not data)
        open_start = time.time()
        with rasterio.open(cog_path) as src:
            open_time = time.time() - open_start
            print(f"[1] COG opened in {open_time:.3f}s (only header read)")
            
            # Verify it's a COG
            overviews = src.overviews(1)
            print(f"    Overviews available: {len(overviews)} levels")
            print(f"    Block size: {src.block_shapes}")
            
            # Transform bbox from WGS84 to file CRS if needed
            if src.crs and not src.crs.is_geographic:
                transformer = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
                minx, miny = transformer.transform(bbox[0], bbox[1])
                maxx, maxy = transformer.transform(bbox[2], bbox[3])
                native_bbox = (minx, miny, maxx, maxy)
            else:
                native_bbox = bbox
            
            # Step 2: Read ONLY the window (COG magic happens here!)
            read_start = time.time()
            window = from_bounds(*native_bbox, src.transform)
            
            # This reads ONLY the tiles that intersect the window
            # For remote files, this triggers HTTP Range Requests
            data = src.read(1, window=window, masked=True)
            
            read_time = time.time() - read_start
            print(f"[2] Window read in {read_time:.3f}s")
            print(f"    Window shape: {data.shape}")
            print(f"    Pixels read: {data.size:,}")
            
            # Estimate bytes read (data size + overhead)
            bytes_read = data.nbytes + 4096  # Add ~4KB for header/index
            print(f"    Est. bytes transferred: {bytes_read / 1024:.2f} KB")
            
            # Step 3: Calculate statistics
            calc_start = time.time()
            valid_data = data.compressed()
            
            if len(valid_data) == 0:
                result = {
                    "min_elevation": None,
                    "max_elevation": None,
                    "mean_elevation": None,
                    "std_elevation": None,
                    "pixel_count": 0
                }
            else:
                result = {
                    "min_elevation": float(np.min(valid_data)),
                    "max_elevation": float(np.max(valid_data)),
                    "mean_elevation": float(np.mean(valid_data)),
                    "std_elevation": float(np.std(valid_data)),
                    "pixel_count": len(valid_data)
                }
            
            calc_time = time.time() - calc_start
            print(f"[3] Stats calculated in {calc_time:.3f}s")
    
    total_time = time.time() - start_time
    
    result["timing"] = {
        "file_open_s": open_time,
        "data_read_s": read_time,
        "calculation_s": calc_time,
        "total_s": total_time,
    }
    result["bytes_transferred"] = bytes_read
    result["file_size_mb"] = file_size
    result["method"] = "CLOUD_NATIVE"
    
    print(f"\n{'='*60}")
    print(f"Results:")
    print(f"  Min elevation:  {result['min_elevation']:.2f}m" if result['min_elevation'] else "  No data")
    print(f"  Max elevation:  {result['max_elevation']:.2f}m" if result['max_elevation'] else "")
    print(f"  Mean elevation: {result['mean_elevation']:.2f}m" if result['mean_elevation'] else "")
    print(f"  Pixels queried: {result['pixel_count']:,}")
    print(f"\n⏱️  TOTAL TIME: {total_time:.3f}s")
    print(f"📦 Data transferred: ~{bytes_read / 1024:.2f} KB (only requested tiles!)")
    if file_size:
        savings = ((file_size * 1024 * 1024) - bytes_read) / (file_size * 1024 * 1024) * 100
        print(f"💰 Bandwidth savings: {savings:.1f}%")
    print(f"{'='*60}\n")
    
    return result


def main():
    parser = argparse.ArgumentParser(description="Cloud-Native Elevation Query Demo")
    parser.add_argument(
        "--index", "-i",
        help="Path to master_spatial_index.parquet for discovery"
    )
    parser.add_argument(
        "--cog", "-c",
        help="Direct path to COG file (local or S3/HTTP URL)"
    )
    parser.add_argument(
        "--bbox", "-b",
        required=True,
        help="Bounding box as 'minx,miny,maxx,maxy' in WGS84"
    )
    
    args = parser.parse_args()
    
    if not args.index and not args.cog:
        print("Error: Must provide either --index or --cog")
        return
    
    # Parse bbox
    bbox = tuple(map(float, args.bbox.split(",")))
    if len(bbox) != 4:
        print("Error: bbox must have 4 values: minx,miny,maxx,maxy")
        return
    
    # If using index, discover files first
    if args.index:
        files = discover_files_from_index(args.index, bbox)
        if not files:
            print("No files found for the given bounding box")
            return
        
        # Query each matching file
        results = []
        for file_info in files:
            # Use local path if available, otherwise S3
            cog_path = file_info.get("local_path") or file_info["s3_path"]
            is_remote = cog_path.startswith(("s3://", "http://", "https://"))
            
            result = query_elevation_cloud_native(cog_path, bbox, is_remote)
            result["source_file"] = file_info["file_name"]
            results.append(result)
        
        return results
    else:
        # Direct COG query
        is_remote = args.cog.startswith(("s3://", "http://", "https://"))
        return query_elevation_cloud_native(args.cog, bbox, is_remote)


if __name__ == "__main__":
    main()
