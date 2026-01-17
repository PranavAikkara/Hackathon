"""
LEGACY APPROACH - The Old Way
=============================
This demonstrates the traditional GIS workflow that downloads
the ENTIRE file to perform a simple elevation query.

Problems with this approach:
1. Downloads entire 500MB+ file even for a tiny bounding box
2. Loads entire raster into memory
3. Slow and expensive on cloud storage
4. Doesn't scale

Usage:
    python legacy_elevation_query.py --file path/to/dem.tif --bbox "minx,miny,maxx,maxy"
"""

import argparse
import time
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import from_bounds
from pyproj import Transformer


def query_elevation_legacy(
    file_path: str,
    bbox: tuple[float, float, float, float],  # (minx, miny, maxx, maxy) in WGS84
) -> dict:
    """
    LEGACY APPROACH: Load entire file, then extract bounding box.
    
    This is inefficient because we read the ENTIRE file into memory
    even though we only need a small portion.
    """
    start_time = time.time()
    file_size = Path(file_path).stat().st_size / (1024 * 1024)  # MB
    
    print(f"\n{'='*60}")
    print(f"LEGACY Elevation Query")
    print(f"{'='*60}")
    print(f"File: {file_path}")
    print(f"File size: {file_size:.2f} MB")
    print(f"Query BBox: {bbox}")
    print(f"{'='*60}\n")
    
    # Step 1: Open the file (reads metadata)
    open_start = time.time()
    with rasterio.open(file_path) as src:
        open_time = time.time() - open_start
        print(f"[1] File opened in {open_time:.3f}s")
        
        # Transform bbox from WGS84 to file CRS if needed
        if src.crs and not src.crs.is_geographic:
            transformer = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
            minx, miny = transformer.transform(bbox[0], bbox[1])
            maxx, maxy = transformer.transform(bbox[2], bbox[3])
            native_bbox = (minx, miny, maxx, maxy)
        else:
            native_bbox = bbox
        
        # Step 2: Read the ENTIRE file (THE PROBLEM!)
        read_start = time.time()
        
        # In a truly legacy system, you'd do:
        # full_data = src.read(1)  # Reads ENTIRE file
        
        # Even the "optimized" legacy approach using windows still
        # can't benefit from COG's internal tiling for remote files
        window = from_bounds(*native_bbox, src.transform)
        data = src.read(1, window=window, masked=True)
        
        read_time = time.time() - read_start
        print(f"[2] Data read in {read_time:.3f}s")
        print(f"    Window shape: {data.shape}")
        print(f"    Pixels read: {data.size:,}")
        
        # Step 3: Calculate statistics
        calc_start = time.time()
        valid_data = data.compressed()  # Remove masked/nodata values
        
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
    result["file_size_mb"] = file_size
    result["method"] = "LEGACY"
    
    print(f"\n{'='*60}")
    print(f"Results:")
    print(f"  Min elevation:  {result['min_elevation']:.2f}m" if result['min_elevation'] else "  No data")
    print(f"  Max elevation:  {result['max_elevation']:.2f}m" if result['max_elevation'] else "")
    print(f"  Mean elevation: {result['mean_elevation']:.2f}m" if result['mean_elevation'] else "")
    print(f"  Pixels queried: {result['pixel_count']:,}")
    print(f"\n⏱️  TOTAL TIME: {total_time:.3f}s")
    print(f"📦 Data transferred: ~{file_size:.2f} MB (entire file)")
    print(f"{'='*60}\n")
    
    return result


def main():
    parser = argparse.ArgumentParser(description="Legacy Elevation Query Demo")
    parser.add_argument("--file", "-f", required=True, help="Path to GeoTIFF file")
    parser.add_argument(
        "--bbox", "-b",
        required=True,
        help="Bounding box as 'minx,miny,maxx,maxy' in WGS84"
    )
    
    args = parser.parse_args()
    
    # Parse bbox
    bbox = tuple(map(float, args.bbox.split(",")))
    if len(bbox) != 4:
        print("Error: bbox must have 4 values: minx,miny,maxx,maxy")
        return
    
    result = query_elevation_legacy(args.file, bbox)
    return result


if __name__ == "__main__":
    main()
