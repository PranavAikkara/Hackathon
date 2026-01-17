"""
S3 Cloud-Native Demo
=====================
Compare reading from S3: Normal TIFF vs COG
This shows the TRUE benefit of COG with HTTP Range Requests.

Usage:
    python s3_comparison.py --bbox "78.5535,17.238,78.554,17.2385"
"""

import argparse
import os
import time

import numpy as np
import rasterio
from rasterio.windows import from_bounds
from pyproj import Transformer

# S3 URIs
COG_S3 = "s3://drone-map-ai-dev/d520d116-d40d-44fe-b4ae-243aa209c324/0632358e-9dd9-49a3-a01a-5115f6803e92/5fc81ac2-Adibatla_DEM_03_07_2025_cog.tif"
NORMAL_S3 = "s3://drone-map-ai-dev/d520d116-d40d-44fe-b4ae-243aa209c324/0632358e-9dd9-49a3-a01a-5115f6803e92/raster/dem/5fc81ac2-Adibatla_DEM_03_07_2025.tif"


def query_s3_raster(
    s3_uri: str,
    bbox: tuple[float, float, float, float],
    label: str = "S3"
) -> dict:
    """
    Query a raster directly from S3 using rasterio.
    For COG files, this uses HTTP Range Requests.
    """
    start_time = time.time()
    
    print(f"\n{'='*60}")
    print(f"{label} Query")
    print(f"{'='*60}")
    print(f"S3 URI: {s3_uri}")
    print(f"Query BBox: {bbox}")
    print(f"{'='*60}\n")
    
    # Configure for S3 access
    env_options = {
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "AWS_NO_SIGN_REQUEST": "NO",  # Use credentials
        "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
        "GDAL_HTTP_MULTIPLEX": "YES",
        "GDAL_HTTP_VERSION": "2",
        "VSI_CACHE": "TRUE",
        "VSI_CACHE_SIZE": "5000000",  # 5MB cache
    }
    
    with rasterio.Env(**env_options):
        # Step 1: Open (for COG, only reads header)
        open_start = time.time()
        with rasterio.open(s3_uri) as src:
            open_time = time.time() - open_start
            print(f"[1] File opened in {open_time:.3f}s")
            
            # Check if COG
            overviews = src.overviews(1)
            is_cog = len(overviews) > 0
            print(f"    Is COG: {is_cog} (overviews: {len(overviews)})")
            print(f"    Block shape: {src.block_shapes}")
            print(f"    Full size: {src.width} x {src.height}")
            
            # Transform bbox
            if src.crs and not src.crs.is_geographic:
                transformer = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
                minx, miny = transformer.transform(bbox[0], bbox[1])
                maxx, maxy = transformer.transform(bbox[2], bbox[3])
                native_bbox = (minx, miny, maxx, maxy)
            else:
                native_bbox = bbox
            
            # Step 2: Read window
            read_start = time.time()
            window = from_bounds(*native_bbox, src.transform)
            data = src.read(1, window=window, masked=True)
            read_time = time.time() - read_start
            
            print(f"[2] Window read in {read_time:.3f}s")
            print(f"    Window shape: {data.shape}")
            print(f"    Pixels read: {data.size:,}")
            
            # Step 3: Calculate stats
            calc_start = time.time()
            valid_data = data.compressed()
            
            if len(valid_data) == 0:
                stats = {"min": None, "max": None, "mean": None}
            else:
                stats = {
                    "min": float(np.min(valid_data)),
                    "max": float(np.max(valid_data)),
                    "mean": float(np.mean(valid_data)),
                }
            calc_time = time.time() - calc_start
            print(f"[3] Stats calculated in {calc_time:.3f}s")
    
    total_time = time.time() - start_time
    
    print(f"\n{'='*60}")
    print(f"Results:")
    if stats["min"] is not None:
        print(f"  Min elevation:  {stats['min']:.2f}m")
        print(f"  Max elevation:  {stats['max']:.2f}m")
        print(f"  Mean elevation: {stats['mean']:.2f}m")
    print(f"\n⏱️  TOTAL TIME: {total_time:.3f}s")
    print(f"{'='*60}\n")
    
    return {
        "total_time": total_time,
        "open_time": open_time,
        "read_time": read_time,
        "stats": stats,
        "is_cog": is_cog,
        "pixels": data.size,
    }


def main():
    parser = argparse.ArgumentParser(description="S3 COG vs Normal TIFF Comparison")
    parser.add_argument(
        "--bbox", "-b",
        default="78.5535,17.238,78.554,17.2385",
        help="Bounding box as 'minx,miny,maxx,maxy' in WGS84"
    )
    parser.add_argument(
        "--cog-only",
        action="store_true",
        help="Only test COG (skip normal TIFF)"
    )
    
    args = parser.parse_args()
    bbox = tuple(map(float, args.bbox.split(",")))
    
    print("\n" + "="*70)
    print("   OmniSpatial: S3 Performance Comparison")
    print("   Normal TIFF vs Cloud Optimized GeoTIFF (COG)")
    print("="*70)
    
    # Test COG
    print("\n>>> Testing COG from S3...")
    cog_result = query_s3_raster(COG_S3, bbox, "COG (Cloud Optimized)")
    
    if not args.cog_only:
        # Test Normal TIFF
        print("\n>>> Testing Normal TIFF from S3...")
        normal_result = query_s3_raster(NORMAL_S3, bbox, "Normal TIFF")
        
        # Summary
        speedup = normal_result["total_time"] / cog_result["total_time"] if cog_result["total_time"] > 0 else 0
        
        print("\n" + "="*70)
        print("   📊 S3 PERFORMANCE COMPARISON")
        print("="*70)
        print(f"""
    ┌────────────────────────────────────────────────────────┐
    │              Normal TIFF          COG                  │
    ├────────────────────────────────────────────────────────┤
    │  Open time:     {normal_result['open_time']:>6.3f}s         {cog_result['open_time']:>6.3f}s            │
    │  Read time:     {normal_result['read_time']:>6.3f}s         {cog_result['read_time']:>6.3f}s            │
    │  Total time:    {normal_result['total_time']:>6.3f}s         {cog_result['total_time']:>6.3f}s            │
    ├────────────────────────────────────────────────────────┤
    │  🚀 COG is {speedup:>5.1f}x faster than Normal TIFF          │
    └────────────────────────────────────────────────────────┘
        """)
    
    return cog_result


if __name__ == "__main__":
    main()
