"""
OmniSpatial COG Ingestion Pipeline
===================================
Converts GeoTIFFs to Cloud Optimized GeoTIFF (COG) format and builds
a GeoParquet spatial index for fast discovery.

Usage:
    python ingest_cog.py --input ./raw_data --output ./processed --s3-prefix s3://bucket/data
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import rasterio
from pyproj import CRS, Transformer
from shapely.geometry import box, mapping


def convert_to_cog(input_path: str, output_path: str) -> str:
    """
    Convert a GeoTIFF to Cloud Optimized GeoTIFF using rasterio.
    
    Args:
        input_path: Path to input GeoTIFF
        output_path: Path for output COG
        
    Returns:
        Path to generated COG file
    """
    from rasterio.enums import Resampling
    
    print(f"  Converting: {Path(input_path).name} -> COG")
    
    # COG profile with optimal settings
    cog_profile = {
        "driver": "COG",
        "compress": "deflate",
        "predictor": 2,  # Horizontal differencing for better compression
        "blocksize": 512,
        "overview_resampling": "lanczos",
    }
    
    with rasterio.open(input_path) as src:
        # Copy data with COG profile
        profile = src.profile.copy()
        profile.update(cog_profile)
        
        # Remove incompatible options
        profile.pop("tiled", None)
        profile.pop("interleave", None)
        profile.pop("blockxsize", None)
        profile.pop("blockysize", None)
        
        with rasterio.open(output_path, "w", **profile) as dst:
            # Read and write in windows for memory efficiency
            for i in range(1, src.count + 1):
                data = src.read(i)
                dst.write(data, i)
    
    print(f"  COG created: {Path(output_path).name}")
    return output_path


def extract_metadata(cog_path: str) -> dict[str, Any]:
    """
    Extract geospatial metadata from a COG file using rasterio.
    
    Args:
        cog_path: Path to COG file
        
    Returns:
        Dictionary containing bbox, crs, resolution, and stats
    """
    with rasterio.open(cog_path) as src:
        bounds = src.bounds
        crs = src.crs
        transform = src.transform
        
        # Calculate resolution
        res_x = abs(transform.a)
        res_y = abs(transform.e)
        
        # Get basic stats from first band (for elevation data)
        data = src.read(1, masked=True)
        min_val = float(data.min()) if data.count() > 0 else None
        max_val = float(data.max()) if data.count() > 0 else None
        
        # Convert bounds to WGS84 for STAC compatibility
        if crs and not crs.is_geographic:
            transformer = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
            min_lon, min_lat = transformer.transform(bounds.left, bounds.bottom)
            max_lon, max_lat = transformer.transform(bounds.right, bounds.top)
            bbox_wgs84 = [min_lon, min_lat, max_lon, max_lat]
        else:
            bbox_wgs84 = [bounds.left, bounds.bottom, bounds.right, bounds.top]
        
        return {
            "bbox": bbox_wgs84,
            "bbox_native": [bounds.left, bounds.bottom, bounds.right, bounds.top],
            "crs": str(crs),
            "epsg": crs.to_epsg() if crs else None,
            "resolution": {"x": res_x, "y": res_y},
            "width": src.width,
            "height": src.height,
            "band_count": src.count,
            "dtype": str(src.dtypes[0]),
            "min_elevation": min_val,
            "max_elevation": max_val,
        }


def create_stac_item(
    file_name: str,
    s3_path: str,
    metadata: dict[str, Any],
    local_path: str = None
) -> dict[str, Any]:
    """
    Create a STAC-compliant Item from file metadata.
    
    Args:
        file_name: Name of the file
        s3_path: S3 URI for the file
        metadata: Extracted metadata dict
        local_path: Optional local file path
        
    Returns:
        STAC Item dictionary
    """
    bbox = metadata["bbox"]
    geometry = mapping(box(*bbox))
    
    item = {
        "type": "Feature",
        "stac_version": "1.0.0",
        "id": Path(file_name).stem,
        "geometry": geometry,
        "bbox": bbox,
        "properties": {
            "datetime": datetime.now(timezone.utc).isoformat(),
            "proj:epsg": metadata["epsg"],
            "proj:shape": [metadata["height"], metadata["width"]],
            "gsd": metadata["resolution"]["x"],
            "min_elevation": metadata["min_elevation"],
            "max_elevation": metadata["max_elevation"],
        },
        "links": [],
        "assets": {
            "data": {
                "href": s3_path,
                "type": "image/tiff; application=geotiff; profile=cloud-optimized",
                "title": "COG Data",
                "roles": ["data"]
            }
        }
    }
    
    if local_path:
        item["assets"]["local"] = {
            "href": local_path,
            "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            "title": "Local COG Copy",
            "roles": ["data"]
        }
    
    return item


def build_spatial_index(items: list[dict], output_path: str) -> str:
    """
    Build a GeoParquet spatial index from STAC items using DuckDB.
    
    Args:
        items: List of STAC Item dictionaries
        output_path: Path for output GeoParquet file
        
    Returns:
        Path to generated GeoParquet file
    """
    conn = duckdb.connect(":memory:")
    
    # Install and load spatial extension
    conn.execute("INSTALL spatial; LOAD spatial;")
    
    # Create table with spatial column
    conn.execute("""
        CREATE TABLE spatial_index (
            file_name VARCHAR,
            s3_path VARCHAR,
            local_path VARCHAR,
            geometry GEOMETRY,
            bbox DOUBLE[],
            crs VARCHAR,
            epsg INTEGER,
            min_elevation DOUBLE,
            max_elevation DOUBLE,
            resolution_x DOUBLE,
            resolution_y DOUBLE,
            width INTEGER,
            height INTEGER,
            properties JSON,
            indexed_at TIMESTAMP
        )
    """)
    
    # Insert each item
    for item in items:
        geom_wkt = f"POLYGON(({item['bbox'][0]} {item['bbox'][1]}, {item['bbox'][2]} {item['bbox'][1]}, {item['bbox'][2]} {item['bbox'][3]}, {item['bbox'][0]} {item['bbox'][3]}, {item['bbox'][0]} {item['bbox'][1]}))"
        
        props = item["properties"]
        s3_path = item["assets"]["data"]["href"]
        local_path = item["assets"].get("local", {}).get("href", None)
        
        conn.execute("""
            INSERT INTO spatial_index VALUES (
                ?, ?, ?, ST_GeomFromText(?), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP
            )
        """, [
            item["id"],
            s3_path,
            local_path,
            geom_wkt,
            item["bbox"],
            f"EPSG:{props.get('proj:epsg', 'unknown')}",
            props.get("proj:epsg"),
            props.get("min_elevation"),
            props.get("max_elevation"),
            props.get("gsd"),
            props.get("gsd"),  # Assuming square pixels for now
            props["proj:shape"][1] if props.get("proj:shape") else None,
            props["proj:shape"][0] if props.get("proj:shape") else None,
            json.dumps(props),
        ])
    
    # Export to GeoParquet
    conn.execute(f"""
        COPY spatial_index TO '{output_path}' (FORMAT PARQUET)
    """)
    
    conn.close()
    print(f"  Created spatial index: {output_path}")
    return output_path


def ingest_directory(
    input_dir: str,
    output_dir: str,
    s3_prefix: str
) -> dict[str, Any]:
    """
    Process all GeoTIFFs in a directory, converting to COG and building index.
    
    Args:
        input_dir: Directory containing input GeoTIFFs
        output_dir: Directory for output COGs and index
        s3_prefix: S3 prefix for generating S3 paths
        
    Returns:
        Summary dict with processing results
    """
    input_path = Path(input_dir)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    # Find all TIFF files
    tiff_files = list(input_path.glob("*.tif")) + list(input_path.glob("*.tiff"))
    
    if not tiff_files:
        print(f"No TIFF files found in {input_dir}")
        return {"processed": 0, "items": []}
    
    print(f"\n{'='*60}")
    print(f"OmniSpatial COG Ingestion Pipeline")
    print(f"{'='*60}")
    print(f"Input directory:  {input_dir}")
    print(f"Output directory: {output_dir}")
    print(f"S3 prefix:        {s3_prefix}")
    print(f"Files to process: {len(tiff_files)}")
    print(f"{'='*60}\n")
    
    stac_items = []
    
    for tiff_file in tiff_files:
        print(f"\nProcessing: {tiff_file.name}")
        
        # 1. Convert to COG
        cog_name = tiff_file.stem + "_cog.tif"
        cog_path = output_path / cog_name
        convert_to_cog(str(tiff_file), str(cog_path))
        
        # 2. Extract metadata
        metadata = extract_metadata(str(cog_path))
        print(f"  BBox: {metadata['bbox']}")
        print(f"  CRS: {metadata['crs']}")
        print(f"  Resolution: {metadata['resolution']}")
        if metadata['min_elevation'] is not None:
            print(f"  Elevation range: {metadata['min_elevation']:.2f} - {metadata['max_elevation']:.2f}")
        
        # 3. Create STAC Item
        s3_path = f"{s3_prefix.rstrip('/')}/{cog_name}"
        item = create_stac_item(
            cog_name,
            s3_path,
            metadata,
            local_path=str(cog_path.absolute())
        )
        stac_items.append(item)
        
        # Save individual STAC item as JSON
        item_json_path = output_path / f"{tiff_file.stem}_stac.json"
        with open(item_json_path, "w") as f:
            json.dump(item, f, indent=2)
        print(f"  STAC Item: {item_json_path.name}")
    
    # 4. Build spatial index
    index_path = output_path / "master_spatial_index.parquet"
    build_spatial_index(stac_items, str(index_path))
    
    print(f"\n{'='*60}")
    print(f"✓ Ingestion complete!")
    print(f"  - Processed: {len(stac_items)} files")
    print(f"  - COGs: {output_path}")
    print(f"  - Index: {index_path}")
    print(f"{'='*60}\n")
    
    return {
        "processed": len(stac_items),
        "items": stac_items,
        "index_path": str(index_path)
    }


def main():
    parser = argparse.ArgumentParser(
        description="OmniSpatial COG Ingestion Pipeline"
    )
    parser.add_argument(
        "--input", "-i",
        required=True,
        help="Input directory containing GeoTIFF files"
    )
    parser.add_argument(
        "--output", "-o",
        required=True,
        help="Output directory for COGs and index"
    )
    parser.add_argument(
        "--s3-prefix",
        default="s3://omnispatial-data/cog",
        help="S3 prefix for file paths in index (default: s3://omnispatial-data/cog)"
    )
    
    args = parser.parse_args()
    
    try:
        result = ingest_directory(args.input, args.output, args.s3_prefix)
        sys.exit(0 if result["processed"] > 0 else 1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
