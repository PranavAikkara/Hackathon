"""
S3 Polygon Query Demo
======================
Query elevation data using complex polygon boundaries, not just bounding boxes.
Supports GeoJSON polygons or WKT strings.

Usage:
    # With a GeoJSON file:
    python s3_polygon_query.py --geojson boundary.geojson

    # With inline WKT:
    python s3_polygon_query.py --wkt "POLYGON((78.553 17.237, 78.555 17.237, 78.555 17.239, 78.553 17.239, 78.553 17.237))"

    # With a complex shape:
    python s3_polygon_query.py --geojson complex_boundary.geojson
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import rasterio
from rasterio.mask import mask
from rasterio.windows import from_bounds
from pyproj import Transformer
from shapely.geometry import shape, mapping, box
from shapely.ops import transform
from shapely import wkt

# S3 URIs
COG_S3 = "s3://drone-map-ai-dev/d520d116-d40d-44fe-b4ae-243aa209c324/0632358e-9dd9-49a3-a01a-5115f6803e92/5fc81ac2-Adibatla_DEM_03_07_2025_cog.tif"
NORMAL_S3 = "s3://drone-map-ai-dev/d520d116-d40d-44fe-b4ae-243aa209c324/0632358e-9dd9-49a3-a01a-5115f6803e92/raster/dem/5fc81ac2-Adibatla_DEM_03_07_2025.tif"


def load_geometry(geojson_path: str = None, wkt_string: str = None):
    """
    Load geometry from GeoJSON file or WKT string.
    Returns a Shapely geometry object.
    """
    if geojson_path:
        with open(geojson_path) as f:
            data = json.load(f)
        
        # Handle FeatureCollection, Feature, or raw geometry
        if data.get("type") == "FeatureCollection":
            geom = shape(data["features"][0]["geometry"])
        elif data.get("type") == "Feature":
            geom = shape(data["geometry"])
        else:
            geom = shape(data)
        
        return geom
    
    elif wkt_string:
        return wkt.loads(wkt_string)
    
    else:
        raise ValueError("Must provide either --geojson or --wkt")


def query_with_polygon(
    s3_uri: str,
    geometry,  # Shapely geometry in WGS84
    label: str = "Query"
) -> dict:
    """
    Query a raster using a complex polygon boundary.
    Uses rasterio.mask to clip to the exact polygon shape.
    """
    start_time = time.time()
    
    # Get bounds for info
    bounds = geometry.bounds
    area_sq_m = geometry.area * 111320 * 111320  # Rough conversion for demo
    
    print(f"\n{'='*60}")
    print(f"{label}")
    print(f"{'='*60}")
    print(f"S3 URI: {s3_uri}")
    print(f"Geometry type: {geometry.geom_type}")
    print(f"Bounds: {bounds}")
    print(f"Num vertices: {len(list(geometry.exterior.coords)) if hasattr(geometry, 'exterior') else 'N/A'}")
    print(f"{'='*60}\n")
    
    # Configure for S3 access
    env_options = {
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "AWS_NO_SIGN_REQUEST": "NO",
        "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
        "GDAL_HTTP_MULTIPLEX": "YES",
        "VSI_CACHE": "TRUE",
        "VSI_CACHE_SIZE": "5000000",
    }
    
    with rasterio.Env(**env_options):
        # Step 1: Open
        open_start = time.time()
        with rasterio.open(s3_uri) as src:
            open_time = time.time() - open_start
            print(f"[1] File opened in {open_time:.3f}s")
            
            # Check if COG
            overviews = src.overviews(1)
            is_cog = len(overviews) > 0
            print(f"    Is COG: {is_cog}")
            
            # Transform geometry to raster CRS
            if src.crs and not src.crs.is_geographic:
                transformer = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
                geom_native = transform(transformer.transform, geometry)
            else:
                geom_native = geometry
            
            # Step 2: Mask/clip to polygon
            read_start = time.time()
            
            # The mask function reads only the tiles needed for the geometry bounds,
            # then clips to the exact polygon shape
            geojson_geom = [mapping(geom_native)]
            
            try:
                out_image, out_transform = mask(
                    src,
                    geojson_geom,
                    crop=True,  # Crop to geometry bounds
                    filled=True,  # Fill outside polygon with nodata
                    nodata=src.nodata if src.nodata else -9999,
                )
                data = np.ma.masked_equal(out_image[0], src.nodata if src.nodata else -9999)
            except Exception as e:
                print(f"    Error during mask: {e}")
                # Fallback to window-based read
                window = from_bounds(*geom_native.bounds, src.transform)
                data = src.read(1, window=window, masked=True)
            
            read_time = time.time() - read_start
            print(f"[2] Data read + masked in {read_time:.3f}s")
            print(f"    Output shape: {data.shape}")
            print(f"    Total pixels: {data.size:,}")
            
            # Step 3: Calculate stats (only valid pixels inside polygon)
            calc_start = time.time()
            valid_data = data.compressed() if hasattr(data, 'compressed') else data[~np.isnan(data)]
            
            if len(valid_data) == 0:
                stats = {"min": None, "max": None, "mean": None, "std": None}
            else:
                stats = {
                    "min": float(np.min(valid_data)),
                    "max": float(np.max(valid_data)),
                    "mean": float(np.mean(valid_data)),
                    "std": float(np.std(valid_data)),
                }
            calc_time = time.time() - calc_start
            print(f"[3] Stats calculated in {calc_time:.3f}s")
            print(f"    Valid pixels: {len(valid_data):,}")
    
    total_time = time.time() - start_time
    
    print(f"\n{'='*60}")
    print(f"Results:")
    if stats["min"] is not None:
        print(f"  Min elevation:  {stats['min']:.2f}m")
        print(f"  Max elevation:  {stats['max']:.2f}m")
        print(f"  Mean elevation: {stats['mean']:.2f}m")
        print(f"  Std deviation:  {stats['std']:.2f}m")
    else:
        print("  No valid data in polygon")
    print(f"\n⏱️  TOTAL TIME: {total_time:.3f}s")
    print(f"{'='*60}\n")
    
    return {
        "total_time": total_time,
        "stats": stats,
        "is_cog": is_cog,
        "valid_pixels": len(valid_data),
    }


def main():
    parser = argparse.ArgumentParser(description="S3 Polygon Query Demo")
    parser.add_argument("--geojson", "-g", help="Path to GeoJSON file with polygon")
    parser.add_argument("--wkt", "-w", help="WKT string of polygon")
    parser.add_argument("--cog-only", action="store_true", help="Only test COG")
    
    args = parser.parse_args()
    
    # Default: create a complex polygon if no input provided
    if not args.geojson and not args.wkt:
        # Create a sample complex polygon (irregular shape within the DEM bounds)
        sample_wkt = """POLYGON((
            78.5535 17.2375,
            78.5538 17.2370,
            78.5545 17.2372,
            78.5548 17.2378,
            78.5545 17.2385,
            78.5540 17.2388,
            78.5535 17.2385,
            78.5532 17.2380,
            78.5535 17.2375
        ))"""
        print("\n⚠️  No geometry provided. Using sample complex polygon.")
        print(f"Sample WKT:\n{sample_wkt}\n")
        geometry = wkt.loads(sample_wkt.replace("\n", " "))
    else:
        geometry = load_geometry(args.geojson, args.wkt)
    
    print("\n" + "="*70)
    print("   OmniSpatial: Complex Polygon Query Demo")
    print("="*70)
    
    # Test COG
    print("\n>>> Testing COG with polygon mask...")
    cog_result = query_with_polygon(COG_S3, geometry, "COG (Cloud Optimized)")
    
    if not args.cog_only:
        # Test Normal TIFF
        print("\n>>> Testing Normal TIFF with polygon mask...")
        normal_result = query_with_polygon(NORMAL_S3, geometry, "Normal TIFF")
        
        # Summary
        speedup = normal_result["total_time"] / cog_result["total_time"] if cog_result["total_time"] > 0 else 0
        
        print("\n" + "="*70)
        print("   📊 POLYGON QUERY COMPARISON")
        print("="*70)
        print(f"""
    Geometry: {geometry.geom_type} with {len(list(geometry.exterior.coords))} vertices
    
    ┌────────────────────────────────────────────────────────┐
    │              Normal TIFF          COG                  │
    ├────────────────────────────────────────────────────────┤
    │  Total time:    {normal_result['total_time']:>6.3f}s         {cog_result['total_time']:>6.3f}s            │
    │  Valid pixels:  {normal_result['valid_pixels']:>10,}     {cog_result['valid_pixels']:>10,}        │
    ├────────────────────────────────────────────────────────┤
    │  🚀 COG is {speedup:>5.1f}x faster than Normal TIFF          │
    └────────────────────────────────────────────────────────┘
        """)
    
    return cog_result


if __name__ == "__main__":
    main()
