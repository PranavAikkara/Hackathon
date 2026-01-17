"""
OmniSpatial Volume Calculator Tool
===================================
Cloud-native implementation of volume and area calculation
using COG with HTTP Range Requests.

This tool calculates:
- Total volume above minimum elevation within a polygon
- Surface area of the analyzed region

Usage:
    from volume_tool import calculate_volume_from_cog
    
    result = calculate_volume_from_cog(
        cog_url="s3://bucket/dem_cog.tif",
        polygon_coordinates=[[lon1, lat1], [lon2, lat2], ...],
        polygon_crs="EPSG:4326"
    )
"""

import logging
import time
from typing import Optional

import numpy as np
import rasterio
from rasterio.mask import mask
from pyproj import CRS, Transformer
from shapely.geometry import Polygon, mapping
import geopandas as gpd

logger = logging.getLogger(__name__)


# Rasterio environment for optimal S3/COG performance
COG_ENV_OPTIONS = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "AWS_NO_SIGN_REQUEST": "NO",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
    "GDAL_HTTP_MULTIPLEX": "YES",
    "GDAL_HTTP_VERSION": "2",
    "VSI_CACHE": "TRUE",
    "VSI_CACHE_SIZE": "5000000",
}


def calculate_volume_from_cog(
    cog_url: str,
    polygon_coordinates: list,
    polygon_crs: str = "EPSG:4326",
    reference_elevation: Optional[float] = None,
) -> dict:
    """
    Calculate volume and area above a reference elevation within a polygon.
    
    Optimized for Cloud Optimized GeoTIFF (COG) - reads only the tiles
    needed for the polygon bounds using HTTP Range Requests.
    
    Args:
        cog_url: URL to COG file (S3, HTTPS, or local path)
        polygon_coordinates: List of [lon, lat] or [x, y] coordinates
        polygon_crs: CRS of input polygon (default: WGS84)
        reference_elevation: Base elevation for volume calc (default: min elevation)
    
    Returns:
        dict with volume_m3, surface_area_m2, elevation stats, and timing
    """
    start_time = time.time()
    timing = {}
    
    # Create polygon geometry
    polygon = Polygon(polygon_coordinates)
    if not polygon.is_valid:
        polygon = polygon.buffer(0)  # Fix self-intersections
    
    logger.info(f"Processing polygon with {len(polygon_coordinates)} vertices")
    logger.info(f"Polygon bounds: {polygon.bounds}")
    
    with rasterio.Env(**COG_ENV_OPTIONS):
        # Step 1: Open COG (only reads header + tile index)
        open_start = time.time()
        with rasterio.open(cog_url) as src:
            timing["open_s"] = time.time() - open_start
            
            raster_crs = src.crs
            is_cog = len(src.overviews(1)) > 0
            
            logger.info(f"COG opened in {timing['open_s']:.3f}s")
            logger.info(f"Is COG: {is_cog}, Overviews: {len(src.overviews(1))}")
            logger.info(f"Block shape: {src.block_shapes}")
            
            # Step 2: Reproject polygon to raster CRS if needed
            transform_start = time.time()
            boundary = gpd.GeoDataFrame(
                index=[0], 
                crs=polygon_crs, 
                geometry=[polygon]
            )
            
            if CRS.from_user_input(polygon_crs) != CRS.from_user_input(raster_crs):
                boundary = boundary.to_crs(raster_crs)
                logger.info(f"Reprojected polygon to {raster_crs}")
            
            timing["transform_s"] = time.time() - transform_start
            
            # Step 3: Clip DEM using polygon mask
            # This is where COG magic happens - only reads tiles that intersect polygon
            mask_start = time.time()
            
            try:
                dem_data, out_transform = mask(
                    src,
                    boundary.geometry,
                    crop=True,
                    filled=True,
                    nodata=src.nodata if src.nodata is not None else -9999
                )
                dem_data = dem_data[0]  # Get first band
                
                timing["mask_read_s"] = time.time() - mask_start
                logger.info(f"Masked read in {timing['mask_read_s']:.3f}s")
                logger.info(f"Output shape: {dem_data.shape}")
                
            except Exception as e:
                logger.error(f"Mask operation failed: {e}")
                return {"error": str(e)}
            
            # Step 4: Handle NoData values
            calc_start = time.time()
            
            nodata_val = src.nodata if src.nodata is not None else -9999
            dem_data = np.where(dem_data == nodata_val, np.nan, dem_data)
            valid_mask = ~np.isnan(dem_data)
            valid_elevations = dem_data[valid_mask]
            
            if valid_elevations.size == 0:
                logger.warning("No valid pixels found within polygon")
                return {
                    "error": "No valid pixels within polygon",
                    "timing": timing
                }
            
            # Step 5: Calculate cell area
            if src.crs.is_geographic:
                # CRS in degrees - convert to meters
                center_lat = (boundary.total_bounds[1] + boundary.total_bounds[3]) / 2
                meters_per_deg_lat = 111320
                meters_per_deg_lon = 111320 * np.cos(np.radians(center_lat))
                
                cell_width_m = abs(src.res[0]) * meters_per_deg_lon
                cell_height_m = abs(src.res[1]) * meters_per_deg_lat
                cell_area = cell_width_m * cell_height_m
            else:
                # Projected CRS - already in meters
                cell_area = abs(src.res[0] * src.res[1])
            
            # Step 6: Calculate elevation statistics
            min_z = float(np.min(valid_elevations))
            max_z = float(np.max(valid_elevations))
            mean_z = float(np.mean(valid_elevations))
            std_z = float(np.std(valid_elevations))
            
            # Step 7: Calculate volume above reference
            ref_z = reference_elevation if reference_elevation is not None else min_z
            
            diff = dem_data - ref_z
            above_ref_mask = (diff > 0) & valid_mask
            
            volume_m3 = float(np.nansum(diff[above_ref_mask]) * cell_area)
            surface_area_m2 = float(np.sum(above_ref_mask) * cell_area)
            
            timing["calculation_s"] = time.time() - calc_start
    
    total_time = time.time() - start_time
    timing["total_s"] = total_time
    
    result = {
        "volume_m3": volume_m3,
        "surface_area_m2": surface_area_m2,
        "reference_elevation_m": ref_z,
        "elevation_stats": {
            "min_m": min_z,
            "max_m": max_z,
            "mean_m": mean_z,
            "std_m": std_z,
        },
        "pixel_stats": {
            "total_pixels": dem_data.size,
            "valid_pixels": int(valid_elevations.size),
            "cell_area_m2": cell_area,
        },
        "is_cog": is_cog,
        "timing": timing,
    }
    
    logger.info(f"Volume: {volume_m3:,.2f} m³")
    logger.info(f"Surface area: {surface_area_m2:,.2f} m²")
    logger.info(f"Total time: {total_time:.3f}s")
    
    return result


# ============================================================================
# Demo / CLI
# ============================================================================

if __name__ == "__main__":
    import argparse
    import json
    
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(message)s"
    )
    
    parser = argparse.ArgumentParser(description="Volume Calculator Tool Demo")
    parser.add_argument(
        "--cog",
        default="s3://drone-map-ai-dev/d520d116-d40d-44fe-b4ae-243aa209c324/0632358e-9dd9-49a3-a01a-5115f6803e92/5fc81ac2-Adibatla_DEM_03_07_2025_cog.tif",
        help="COG URL (S3 or local)"
    )
    parser.add_argument(
        "--wkt",
        help="Polygon as WKT string"
    )
    
    args = parser.parse_args()
    
    # Default polygon if not provided
    if args.wkt:
        from shapely import wkt
        polygon = wkt.loads(args.wkt)
        coords = list(polygon.exterior.coords)
    else:
        # Sample polygon within the DEM bounds
        coords = [
            [78.5535, 17.2375],
            [78.5538, 17.2370],
            [78.5545, 17.2372],
            [78.5548, 17.2378],
            [78.5545, 17.2385],
            [78.5540, 17.2388],
            [78.5535, 17.2385],
            [78.5532, 17.2380],
            [78.5535, 17.2375],  # Close the polygon
        ]
    
    print("\n" + "="*60)
    print("   OmniSpatial Volume Calculator Tool")
    print("="*60)
    print(f"\nCOG: {args.cog}")
    print(f"Polygon vertices: {len(coords)}")
    print("="*60 + "\n")
    
    result = calculate_volume_from_cog(
        cog_url=args.cog,
        polygon_coordinates=coords,
        polygon_crs="EPSG:4326"
    )
    
    print("\n" + "="*60)
    print("   📊 RESULTS")
    print("="*60)
    print(f"""
    Volume:           {result['volume_m3']:>15,.2f} m³
    Surface Area:     {result['surface_area_m2']:>15,.2f} m²
    Reference Elev:   {result['reference_elevation_m']:>15.2f} m
    
    Elevation Range:  {result['elevation_stats']['min_m']:.2f} - {result['elevation_stats']['max_m']:.2f} m
    Mean Elevation:   {result['elevation_stats']['mean_m']:.2f} m
    
    Pixels Analyzed:  {result['pixel_stats']['valid_pixels']:,}
    Cell Size:        {result['pixel_stats']['cell_area_m2']:.4f} m²
    
    ⏱️  TIMING:
        Open COG:     {result['timing']['open_s']:.3f}s
        Mask + Read:  {result['timing']['mask_read_s']:.3f}s
        Calculate:    {result['timing']['calculation_s']:.3f}s
        ─────────────────────
        Total:        {result['timing']['total_s']:.3f}s
    """)
    print("="*60 + "\n")
