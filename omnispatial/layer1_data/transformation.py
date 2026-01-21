"""
Layer 1: Data Foundation - Transformation Module

Converts raw geospatial files to cloud-native formats:
- Vector → GeoParquet (using GeoPandas/PyArrow)
- Raster → Cloud Optimized GeoTIFF (using rasterio)
"""

import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import geopandas as gpd
import pyarrow as pa
import pyarrow.parquet as pq
from rich.console import Console

from .inspection import GeospatialMetadata, inspect_file
from .reception import AzureBlobStorage, FileFormat, detect_file_format

console = Console()


def transform_to_geoparquet(
    input_path: str | Path,
    output_path: Optional[str | Path] = None,
    target_crs: str = "EPSG:4326",
    compression: str = "snappy",
) -> tuple[Path, GeospatialMetadata]:
    """
    Convert vector geospatial file to GeoParquet format.
    
    Uses GeoPandas for reading and writing with proper geometry encoding.
    
    Args:
        input_path: Path to input vector file
        output_path: Path for output GeoParquet (auto-generated if None)
        target_crs: Target CRS for reprojection (default WGS84)
        compression: Parquet compression codec
        
    Returns:
        Tuple of (output_path, metadata)
    """
    input_path = Path(input_path)
    
    if output_path is None:
        output_path = input_path.with_suffix(".parquet")
    else:
        output_path = Path(output_path)
    
    console.print(f"[bold yellow]Converting to GeoParquet:[/bold yellow] {input_path.name}")
    
    # Read the vector file using GeoPandas
    gdf = gpd.read_file(input_path)
    
    console.print(f"  Loaded {len(gdf)} features")
    
    # Reproject to target CRS if needed
    if gdf.crs is not None and str(gdf.crs) != target_crs:
        console.print(f"  Reprojecting from {gdf.crs} to {target_crs}")
        gdf = gdf.to_crs(target_crs)
    elif gdf.crs is None:
        console.print(f"  [yellow]Warning: No CRS found, assuming {target_crs}[/yellow]")
        gdf = gdf.set_crs(target_crs)
    
    # Write to GeoParquet
    gdf.to_parquet(
        output_path,
        compression=compression,
        index=False,
    )
    
    console.print(f"[bold green]✓ Created GeoParquet:[/bold green] {output_path.name}")
    console.print(f"  Size: {output_path.stat().st_size / 1024:.1f} KB")
    
    # Inspect the output file
    metadata = inspect_file(output_path)
    
    return output_path, metadata


def transform_to_cog(
    input_path: str | Path,
    output_path: Optional[str | Path] = None,
    target_crs: str = "EPSG:4326",
    blocksize: int = 512,
) -> tuple[Path, GeospatialMetadata]:
    """
    Convert raster file to Cloud Optimized GeoTIFF (COG).
    
    Uses rio-cogeo (rasterio CLI) for COG creation with proper tiling and overviews.
    
    Args:
        input_path: Path to input raster file
        output_path: Path for output COG (auto-generated if None)
        target_crs: Target CRS for reprojection
        blocksize: Internal tile size
        
    Returns:
        Tuple of (output_path, metadata)
    """
    input_path = Path(input_path)
    
    if output_path is None:
        output_path = input_path.with_stem(f"{input_path.stem}_cog").with_suffix(".tif")
    else:
        output_path = Path(output_path)
    
    console.print(f"[bold yellow]Converting to COG:[/bold yellow] {input_path.name}")
    
    # Use rio cogeo for COG creation
    # This creates internal tiling and overviews for efficient HTTP range requests
    try:
        cmd = [
            "rio", "cogeo", "create",
            str(input_path),
            str(output_path),
            "--blocksize", str(blocksize),
            "--overview-level", "5",
            "--overview-resampling", "average",
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode != 0:
            # Fallback: Use GDAL translate directly
            console.print("  [yellow]rio-cogeo not available, using GDAL translate[/yellow]")
            cmd = [
                "gdal_translate",
                "-of", "COG",
                "-co", f"BLOCKSIZE={blocksize}",
                "-co", "COMPRESS=LZW",
                str(input_path),
                str(output_path),
            ]
            subprocess.run(cmd, check=True)
        
        console.print(f"[bold green]✓ Created COG:[/bold green] {output_path.name}")
        console.print(f"  Size: {output_path.stat().st_size / 1024:.1f} KB")
        
        # Inspect the output
        metadata = inspect_file(output_path)
        
        return output_path, metadata
        
    except subprocess.CalledProcessError as e:
        console.print(f"[red]COG creation failed: {e}[/red]")
        raise
    except FileNotFoundError:
        console.print("[red]GDAL tools not found. Please install GDAL.[/red]")
        raise


def transform_file(
    input_path: str | Path,
    output_dir: Optional[str | Path] = None,
    target_crs: str = "EPSG:4326",
) -> tuple[Path, GeospatialMetadata]:
    """
    Transform any supported geospatial file to cloud-native format.
    
    Automatically detects file type and applies appropriate transformation:
    - Vector files → GeoParquet
    - Raster files → COG
    
    Args:
        input_path: Path to input file
        output_dir: Directory for output (same as input if None)
        target_crs: Target CRS for output
        
    Returns:
        Tuple of (output_path, metadata)
    """
    input_path = Path(input_path)
    file_format = detect_file_format(input_path)
    
    if output_dir:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
    else:
        output_dir = input_path.parent
    
    if file_format in {
        FileFormat.SHAPEFILE,
        FileFormat.GEOJSON,
        FileFormat.KML,
        FileFormat.CSV,
        FileFormat.GEOPACKAGE,
    }:
        output_path = output_dir / f"{input_path.stem}.parquet"
        return transform_to_geoparquet(input_path, output_path, target_crs)
    
    elif file_format == FileFormat.GEOTIFF:
        output_path = output_dir / f"{input_path.stem}_cog.tif"
        return transform_to_cog(input_path, output_path, target_crs)
    
    elif file_format == FileFormat.PARQUET:
        console.print(f"[yellow]File already in Parquet format:[/yellow] {input_path.name}")
        metadata = inspect_file(input_path)
        return input_path, metadata
    
    else:
        raise ValueError(f"Unsupported file format for transformation: {file_format}")


def upload_transformed_file(
    file_path: str | Path,
    storage: Optional[AzureBlobStorage] = None,
) -> str:
    """
    Upload a transformed file to Azure Blob Storage production container.
    
    Args:
        file_path: Path to the transformed file
        storage: AzureBlobStorage instance (creates one if None)
        
    Returns:
        The blob URL
    """
    if storage is None:
        storage = AzureBlobStorage()
    
    file_path = Path(file_path)
    
    return storage.upload_file(file_path, container="production")
