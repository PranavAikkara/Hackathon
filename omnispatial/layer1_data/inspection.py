"""
Layer 1: Data Foundation - Inspection Module

Extracts metadata from geospatial files using GDAL/Fiona without loading full data.
Extracts: CRS, bounding box, column schema, geometry types.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import fiona
import rasterio
from rich.console import Console
from shapely.geometry import box

from .reception import FileFormat, detect_file_format, is_raster_format, is_vector_format

console = Console()


@dataclass
class ColumnInfo:
    """Information about a data column."""
    name: str
    dtype: str
    nullable: bool = True
    description: Optional[str] = None


@dataclass
class GeospatialMetadata:
    """
    Extracted metadata from a geospatial file.
    
    This metadata is used for STAC cataloging and SQL query generation.
    """
    file_path: str
    file_format: FileFormat
    
    # Coordinate Reference System
    crs: Optional[str] = None
    crs_wkt: Optional[str] = None
    
    # Spatial extent
    bounds: Optional[tuple[float, float, float, float]] = None  # (minx, miny, maxx, maxy)
    
    # For vector data
    geometry_type: Optional[str] = None
    feature_count: Optional[int] = None
    columns: list[ColumnInfo] = field(default_factory=list)
    
    # For raster data
    width: Optional[int] = None
    height: Optional[int] = None
    band_count: Optional[int] = None
    dtype: Optional[str] = None
    nodata: Optional[float] = None
    
    # Additional metadata
    driver: Optional[str] = None
    layer_name: Optional[str] = None
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "file_path": self.file_path,
            "file_format": self.file_format.value,
            "crs": self.crs,
            "crs_wkt": self.crs_wkt,
            "bounds": self.bounds,
            "geometry_type": self.geometry_type,
            "feature_count": self.feature_count,
            "columns": [
                {"name": c.name, "dtype": c.dtype, "nullable": c.nullable}
                for c in self.columns
            ],
            "width": self.width,
            "height": self.height,
            "band_count": self.band_count,
            "dtype": self.dtype,
            "nodata": self.nodata,
            "driver": self.driver,
            "layer_name": self.layer_name,
        }
    
    @property
    def bbox_geometry(self):
        """Get the bounding box as a Shapely geometry."""
        if self.bounds:
            return box(*self.bounds)
        return None


def _map_fiona_type_to_standard(fiona_type: str) -> str:
    """Map Fiona field types to standard type names."""
    type_map = {
        "int": "int64",
        "int32": "int32",
        "int64": "int64",
        "float": "float64",
        "str": "string",
        "date": "date",
        "datetime": "datetime",
        "time": "time",
        "bool": "boolean",
    }
    
    # Handle "str:N" format (string with max length)
    if ":" in fiona_type:
        base_type = fiona_type.split(":")[0]
        return type_map.get(base_type, fiona_type)
    
    return type_map.get(fiona_type, fiona_type)


def inspect_vector(file_path: str | Path) -> GeospatialMetadata:
    """
    Inspect a vector geospatial file using Fiona.
    
    Extracts metadata without loading all features into memory.
    
    Args:
        file_path: Path to the vector file
        
    Returns:
        GeospatialMetadata with extracted information
    """
    file_path = Path(file_path)
    file_format = detect_file_format(file_path)
    
    with fiona.open(file_path) as src:
        # Extract CRS
        crs = None
        crs_wkt = None
        if src.crs:
            crs = src.crs.to_string() if hasattr(src.crs, 'to_string') else str(src.crs)
            crs_wkt = src.crs.to_wkt() if hasattr(src.crs, 'to_wkt') else None
        
        # Extract bounds (minx, miny, maxx, maxy)
        bounds = src.bounds if src.bounds else None
        
        # Extract schema information
        schema = src.schema
        geometry_type = schema.get("geometry", "Unknown")
        
        # Extract column information
        columns = []
        for col_name, col_type in schema.get("properties", {}).items():
            columns.append(ColumnInfo(
                name=col_name,
                dtype=_map_fiona_type_to_standard(col_type),
            ))
        
        # Add geometry column
        columns.insert(0, ColumnInfo(
            name="geometry",
            dtype="geometry",
            description=f"Geometry type: {geometry_type}",
        ))
        
        metadata = GeospatialMetadata(
            file_path=str(file_path),
            file_format=file_format,
            crs=crs,
            crs_wkt=crs_wkt,
            bounds=bounds,
            geometry_type=geometry_type,
            feature_count=len(src),
            columns=columns,
            driver=src.driver,
            layer_name=src.name if hasattr(src, 'name') else None,
        )
    
    console.print(f"[bold blue]Inspected vector file:[/bold blue] {file_path.name}")
    console.print(f"  CRS: {metadata.crs}")
    console.print(f"  Bounds: {metadata.bounds}")
    console.print(f"  Geometry: {metadata.geometry_type}")
    console.print(f"  Features: {metadata.feature_count}")
    console.print(f"  Columns: {len(metadata.columns)}")
    
    return metadata


def inspect_raster(file_path: str | Path) -> GeospatialMetadata:
    """
    Inspect a raster geospatial file using Rasterio.
    
    Extracts metadata without loading pixel data into memory.
    
    Args:
        file_path: Path to the raster file
        
    Returns:
        GeospatialMetadata with extracted information
    """
    file_path = Path(file_path)
    file_format = detect_file_format(file_path)
    
    with rasterio.open(file_path) as src:
        # Extract CRS
        crs = src.crs.to_string() if src.crs else None
        crs_wkt = src.crs.to_wkt() if src.crs else None
        
        # Extract bounds
        bounds = tuple(src.bounds) if src.bounds else None
        
        metadata = GeospatialMetadata(
            file_path=str(file_path),
            file_format=file_format,
            crs=crs,
            crs_wkt=crs_wkt,
            bounds=bounds,
            width=src.width,
            height=src.height,
            band_count=src.count,
            dtype=str(src.dtypes[0]) if src.dtypes else None,
            nodata=src.nodata,
            driver=src.driver,
        )
    
    console.print(f"[bold blue]Inspected raster file:[/bold blue] {file_path.name}")
    console.print(f"  CRS: {metadata.crs}")
    console.print(f"  Bounds: {metadata.bounds}")
    console.print(f"  Size: {metadata.width}x{metadata.height}")
    console.print(f"  Bands: {metadata.band_count}")
    console.print(f"  Dtype: {metadata.dtype}")
    
    return metadata


def inspect_file(file_path: str | Path) -> GeospatialMetadata:
    """
    Inspect any supported geospatial file.
    
    Automatically detects file type and calls the appropriate inspector.
    
    Args:
        file_path: Path to the geospatial file
        
    Returns:
        GeospatialMetadata with extracted information
    """
    file_path = Path(file_path)
    file_format = detect_file_format(file_path)
    
    # Handle parquet files specially (Fiona doesn't support them)
    if file_format == FileFormat.PARQUET:
        return inspect_parquet(file_path)
    elif is_vector_format(file_format):
        return inspect_vector(file_path)
    elif is_raster_format(file_format):
        return inspect_raster(file_path)
    else:
        raise ValueError(f"Cannot inspect file format: {file_format}")


def inspect_parquet(file_path: str | Path) -> GeospatialMetadata:
    """
    Inspect a GeoParquet file using GeoPandas.
    
    Args:
        file_path: Path to the GeoParquet file
        
    Returns:
        GeospatialMetadata with extracted information
    """
    import geopandas as gpd
    
    file_path = Path(file_path)
    
    # Read only metadata (no data loading)
    gdf = gpd.read_parquet(file_path)
    
    # Extract CRS
    crs = str(gdf.crs) if gdf.crs else None
    crs_wkt = gdf.crs.to_wkt() if gdf.crs else None
    
    # Get bounds
    bounds = tuple(gdf.total_bounds) if len(gdf) > 0 else None
    
    # Get geometry type
    if len(gdf) > 0:
        geom_types = gdf.geometry.geom_type.unique()
        geometry_type = geom_types[0] if len(geom_types) == 1 else "Mixed"
    else:
        geometry_type = "Unknown"
    
    # Build column info
    columns = [
        ColumnInfo(name="geometry", dtype="geometry", description=f"Geometry type: {geometry_type}")
    ]
    for col in gdf.columns:
        if col != "geometry" and col != gdf._geometry_column_name:
            dtype = str(gdf[col].dtype)
            columns.append(ColumnInfo(name=col, dtype=dtype))
    
    metadata = GeospatialMetadata(
        file_path=str(file_path),
        file_format=FileFormat.PARQUET,
        crs=crs,
        crs_wkt=crs_wkt,
        bounds=bounds,
        geometry_type=geometry_type,
        feature_count=len(gdf),
        columns=columns,
        driver="GeoParquet",
    )
    
    console.print(f"[bold blue]Inspected GeoParquet file:[/bold blue] {file_path.name}")
    console.print(f"  CRS: {metadata.crs}")
    console.print(f"  Bounds: {metadata.bounds}")
    console.print(f"  Geometry: {metadata.geometry_type}")
    console.print(f"  Features: {metadata.feature_count}")
    console.print(f"  Columns: {len(metadata.columns)}")
    
    return metadata
