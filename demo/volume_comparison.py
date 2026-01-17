"""
Volume Calculator: Legacy vs Cloud-Native Comparison
=====================================================
Compare volume calculation performance between Normal TIFF and COG.

Usage:
    python volume_comparison.py
    python volume_comparison.py --wkt "POLYGON((...))"
"""

import argparse
import logging
import time

import numpy as np
import rasterio
from rasterio.mask import mask
from pyproj import CRS
from shapely.geometry import Polygon
from shapely import wkt as shapely_wkt
import geopandas as gpd

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

# S3 URIs
COG_S3 = "s3://drone-map-ai-dev/5fc81ac2-Adibatla_DEM_03_07_2025_cog.tif"
NORMAL_S3 = "s3://drone-map-ai-dev/d520d116-d40d-44fe-b4ae-243aa209c324/0632358e-9dd9-49a3-a01a-5115f6803e92/raster/dem/5fc81ac2-Adibatla_DEM_03_07_2025.tif"


# COG-optimized environment
COG_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "AWS_NO_SIGN_REQUEST": "NO",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
    "GDAL_HTTP_MULTIPLEX": "YES",
    "GDAL_HTTP_VERSION": "2",
    "VSI_CACHE": "TRUE",
    "VSI_CACHE_SIZE": "5000000",
}


def calculate_volume(
    dem_url: str,
    polygon_coords: list,
    label: str = "Query"
) -> dict:
    """
    Calculate volume above minimum elevation within a polygon.
    Works with both Normal TIFF and COG files.
    """
    start_time = time.time()
    
    polygon = Polygon(polygon_coords)
    if not polygon.is_valid:
        polygon = polygon.buffer(0)
    
    print(f"\n{'='*60}")
    print(f"{label}")
    print(f"{'='*60}")
    print(f"DEM: {dem_url.split('/')[-1]}")
    print(f"Polygon vertices: {len(polygon_coords)}")
    print(f"{'='*60}\n")
    
    with rasterio.Env(**COG_ENV):
        # Step 1: Open file
        open_start = time.time()
        with rasterio.open(dem_url) as src:
            open_time = time.time() - open_start
            
            is_cog = len(src.overviews(1)) > 0
            print(f"[1] File opened in {open_time:.3f}s")
            print(f"    Is COG: {is_cog}")
            print(f"    Block shape: {src.block_shapes}")
            
            # Step 2: Reproject polygon
            transform_start = time.time()
            boundary = gpd.GeoDataFrame(
                index=[0], 
                crs="EPSG:4326", 
                geometry=[polygon]
            )
            if CRS.from_user_input("EPSG:4326") != CRS.from_user_input(src.crs):
                boundary = boundary.to_crs(src.crs)
            transform_time = time.time() - transform_start
            
            # Step 3: Mask and read
            mask_start = time.time()
            dem_data, out_transform = mask(
                src,
                boundary.geometry,
                crop=True,
                filled=True,
                nodata=src.nodata if src.nodata is not None else -9999
            )
            dem_data = dem_data[0]
            mask_time = time.time() - mask_start
            
            print(f"[2] Mask + Read in {mask_time:.3f}s")
            print(f"    Output shape: {dem_data.shape}")
            
            # Step 4: Calculate volume
            calc_start = time.time()
            
            nodata_val = src.nodata if src.nodata is not None else -9999
            dem_data = np.where(dem_data == nodata_val, np.nan, dem_data)
            valid_mask = ~np.isnan(dem_data)
            valid_elevations = dem_data[valid_mask]
            
            if valid_elevations.size == 0:
                return {"error": "No valid pixels"}
            
            # Cell area calculation
            if src.crs.is_geographic:
                center_lat = (boundary.total_bounds[1] + boundary.total_bounds[3]) / 2
                cell_area = abs(src.res[0]) * 111320 * np.cos(np.radians(center_lat)) * \
                           abs(src.res[1]) * 111320
            else:
                cell_area = abs(src.res[0] * src.res[1])
            
            min_z = float(np.min(valid_elevations))
            max_z = float(np.max(valid_elevations))
            mean_z = float(np.mean(valid_elevations))
            
            diff = dem_data - min_z
            above_mask = (diff > 0) & valid_mask
            volume_m3 = float(np.nansum(diff[above_mask]) * cell_area)
            surface_area_m2 = float(np.sum(above_mask) * cell_area)
            
            calc_time = time.time() - calc_start
            print(f"[3] Calculation in {calc_time:.3f}s")
    
    total_time = time.time() - start_time
    
    print(f"\n{'='*60}")
    print(f"Results:")
    print(f"  Volume:         {volume_m3:>15,.2f} m³")
    print(f"  Surface Area:   {surface_area_m2:>15,.2f} m²")
    print(f"  Elevation:      {min_z:.2f} - {max_z:.2f} m")
    print(f"\n⏱️  TOTAL TIME: {total_time:.3f}s")
    print(f"{'='*60}\n")
    
    return {
        "volume_m3": volume_m3,
        "surface_area_m2": surface_area_m2,
        "min_elevation": min_z,
        "max_elevation": max_z,
        "mean_elevation": mean_z,
        "valid_pixels": int(valid_elevations.size),
        "timing": {
            "open_s": open_time,
            "mask_read_s": mask_time,
            "calc_s": calc_time,
            "total_s": total_time,
        },
        "is_cog": is_cog,
    }


def main():
    parser = argparse.ArgumentParser(description="Volume Calculation Comparison")
    parser.add_argument("--wkt", help="Polygon as WKT string")
    parser.add_argument("--cog-only", action="store_true", help="Only test COG")
    
    args = parser.parse_args()
    
    # Default polygon
    if args.wkt:
        polygon = shapely_wkt.loads(args.wkt)
        coords = list(polygon.exterior.coords)
    else:
        coords = [
            [78.5535, 17.2375],
            [78.5538, 17.2370],
            [78.5545, 17.2372],
            [78.5548, 17.2378],
            [78.5545, 17.2385],
            [78.5540, 17.2388],
            [78.5535, 17.2385],
            [78.5532, 17.2380],
            [78.5535, 17.2375],
        ]
    
    print("\n" + "="*70)
    print("   OmniSpatial: Volume Calculator Comparison")
    print("   Normal TIFF vs Cloud Optimized GeoTIFF (COG)")
    print("="*70)
    
    # Test COG
    print("\n>>> Testing COG...")
    cog_result = calculate_volume(COG_S3, coords, "COG (Cloud Optimized)")
    
    if not args.cog_only:
        # Test Normal TIFF
        print("\n>>> Testing Normal TIFF...")
        normal_result = calculate_volume(NORMAL_S3, coords, "Normal TIFF")
        
        # Comparison
        speedup = normal_result["timing"]["total_s"] / cog_result["timing"]["total_s"]
        
        print("\n" + "="*70)
        print("   📊 VOLUME CALCULATION COMPARISON")
        print("="*70)
        print(f"""
    Polygon: {len(coords)} vertices
    
    ┌────────────────────────────────────────────────────────────────┐
    │                    Normal TIFF          COG                    │
    ├────────────────────────────────────────────────────────────────┤
    │  Open time:        {normal_result['timing']['open_s']:>6.3f}s         {cog_result['timing']['open_s']:>6.3f}s              │
    │  Mask + Read:      {normal_result['timing']['mask_read_s']:>6.3f}s         {cog_result['timing']['mask_read_s']:>6.3f}s              │
    │  Calculation:      {normal_result['timing']['calc_s']:>6.3f}s         {cog_result['timing']['calc_s']:>6.3f}s              │
    │  ──────────────────────────────────────────────────────────    │
    │  Total time:       {normal_result['timing']['total_s']:>6.3f}s         {cog_result['timing']['total_s']:>6.3f}s              │
    ├────────────────────────────────────────────────────────────────┤
    │  Volume:     {normal_result['volume_m3']:>12,.0f} m³    {cog_result['volume_m3']:>12,.0f} m³          │
    │  Area:       {normal_result['surface_area_m2']:>12,.0f} m²    {cog_result['surface_area_m2']:>12,.0f} m²          │
    ├────────────────────────────────────────────────────────────────┤
    │  🚀 COG is {speedup:>5.1f}x faster than Normal TIFF                    │
    └────────────────────────────────────────────────────────────────┘
        """)
    
    return cog_result


if __name__ == "__main__":
    main()
