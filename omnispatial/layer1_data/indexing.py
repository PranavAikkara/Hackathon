"""
Layer 1: Data Foundation - Indexing Module

Applies spatial indexing and sorting for optimized query performance:
- Hilbert Curve spatial sorting for GeoParquet
- S2 cell indexing for efficient spatial lookups
"""

from pathlib import Path
from typing import Optional

import geopandas as gpd
import numpy as np
from rich.console import Console
from shapely.geometry import Point

console = Console()


def _hilbert_distance(x: float, y: float, order: int = 16) -> int:
    """
    Calculate Hilbert curve distance for a 2D point.
    
    The Hilbert curve provides locality-preserving ordering,
    meaning nearby points in 2D space have nearby indices.
    
    Args:
        x: Normalized x coordinate (0-1)
        y: Normalized y coordinate (0-1)
        order: Hilbert curve order (precision)
        
    Returns:
        Hilbert distance (integer index)
    """
    # Scale to grid
    n = 2 ** order
    ix = int(x * (n - 1))
    iy = int(y * (n - 1))
    
    # Clamp to valid range
    ix = max(0, min(n - 1, ix))
    iy = max(0, min(n - 1, iy))
    
    # Calculate Hilbert distance
    d = 0
    s = n // 2
    
    while s > 0:
        rx = 1 if (ix & s) > 0 else 0
        ry = 1 if (iy & s) > 0 else 0
        d += s * s * ((3 * rx) ^ ry)
        
        # Rotate
        if ry == 0:
            if rx == 1:
                ix = s - 1 - ix
                iy = s - 1 - iy
            ix, iy = iy, ix
        
        s //= 2
    
    return d


def calculate_hilbert_index(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Add Hilbert curve index to a GeoDataFrame.
    
    This enables efficient spatial sorting for GeoParquet files.
    Data sorted by Hilbert index will have nearby geometries
    stored close together, enabling efficient spatial queries.
    
    Args:
        gdf: Input GeoDataFrame
        
    Returns:
        GeoDataFrame with 'hilbert_index' column
    """
    console.print("[bold yellow]Calculating Hilbert indices...[/bold yellow]")
    
    # Get bounds for normalization
    total_bounds = gdf.total_bounds  # (minx, miny, maxx, maxy)
    minx, miny, maxx, maxy = total_bounds
    
    # Handle edge case of single point or line
    width = maxx - minx if maxx != minx else 1
    height = maxy - miny if maxy != miny else 1
    
    # Calculate centroid coordinates
    centroids = gdf.geometry.centroid
    
    # Normalize to 0-1 range and calculate Hilbert index
    hilbert_indices = []
    for centroid in centroids:
        if centroid is None or centroid.is_empty:
            hilbert_indices.append(0)
        else:
            nx = (centroid.x - minx) / width
            ny = (centroid.y - miny) / height
            hilbert_indices.append(_hilbert_distance(nx, ny))
    
    gdf = gdf.copy()
    gdf["hilbert_index"] = hilbert_indices
    
    console.print(f"  Added Hilbert indices for {len(gdf)} features")
    
    return gdf


def sort_by_hilbert(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Sort a GeoDataFrame by Hilbert curve index.
    
    Args:
        gdf: Input GeoDataFrame (must have 'hilbert_index' column)
        
    Returns:
        Sorted GeoDataFrame
    """
    if "hilbert_index" not in gdf.columns:
        gdf = calculate_hilbert_index(gdf)
    
    gdf_sorted = gdf.sort_values("hilbert_index").reset_index(drop=True)
    console.print("[bold green]✓ Sorted by Hilbert index[/bold green]")
    
    return gdf_sorted


def calculate_s2_cell(lat: float, lon: float, level: int = 12) -> str:
    """
    Calculate S2 cell token for a lat/lon coordinate.
    
    S2 cells provide hierarchical spatial indexing used by
    Google Maps and other large-scale geospatial systems.
    
    Note: This is a simplified implementation. For production,
    use the python-s2geometry library.
    
    Args:
        lat: Latitude (WGS84)
        lon: Longitude (WGS84)
        level: S2 cell level (0-30, higher = smaller cells)
        
    Returns:
        S2 cell token string
    """
    # Simplified S2-like grid cell calculation
    # For production, use: pip install s2geometry
    
    # Normalize to 0-1 range
    nx = (lon + 180) / 360
    ny = (lat + 90) / 180
    
    # Create hierarchical cell ID
    cell_parts = []
    for i in range(level):
        scale = 2 ** (i + 1)
        cx = int(nx * scale) % 2
        cy = int(ny * scale) % 2
        cell_parts.append(str(cx * 2 + cy))
    
    return "".join(cell_parts)


def add_s2_index(gdf: gpd.GeoDataFrame, level: int = 12) -> gpd.GeoDataFrame:
    """
    Add S2 cell index to a GeoDataFrame.
    
    Args:
        gdf: Input GeoDataFrame (must be in WGS84/EPSG:4326)
        level: S2 cell level
        
    Returns:
        GeoDataFrame with 's2_cell' column
    """
    console.print(f"[bold yellow]Calculating S2 cell indices (level {level})...[/bold yellow]")
    
    # Ensure WGS84
    if gdf.crs and str(gdf.crs) != "EPSG:4326":
        gdf = gdf.to_crs("EPSG:4326")
    
    # Calculate S2 cells from centroids
    centroids = gdf.geometry.centroid
    s2_cells = []
    
    for centroid in centroids:
        if centroid is None or centroid.is_empty:
            s2_cells.append("")
        else:
            s2_cells.append(calculate_s2_cell(centroid.y, centroid.x, level))
    
    gdf = gdf.copy()
    gdf["s2_cell"] = s2_cells
    
    console.print(f"  Added S2 cell indices for {len(gdf)} features")
    
    return gdf


def apply_spatial_indexing(
    input_path: str | Path,
    output_path: Optional[str | Path] = None,
    add_hilbert: bool = True,
    add_s2: bool = True,
    sort: bool = True,
) -> Path:
    """
    Apply spatial indexing to a GeoParquet file.
    
    This prepares the file for efficient spatial queries by:
    1. Adding Hilbert curve indices
    2. Adding S2 cell indices
    3. Sorting by Hilbert index for locality
    
    Args:
        input_path: Path to input GeoParquet
        output_path: Path for output (overwrites input if None)
        add_hilbert: Whether to add Hilbert indices
        add_s2: Whether to add S2 cell indices
        sort: Whether to sort by Hilbert index
        
    Returns:
        Path to the indexed file
    """
    input_path = Path(input_path)
    output_path = Path(output_path) if output_path else input_path
    
    console.print(f"[bold blue]Applying spatial indexing:[/bold blue] {input_path.name}")
    
    # Read GeoParquet
    gdf = gpd.read_parquet(input_path)
    
    # Apply indexing
    if add_hilbert:
        gdf = calculate_hilbert_index(gdf)
    
    if add_s2:
        gdf = add_s2_index(gdf)
    
    if sort and "hilbert_index" in gdf.columns:
        gdf = sort_by_hilbert(gdf)
    
    # Write back
    gdf.to_parquet(output_path, index=False)
    
    console.print(f"[bold green]✓ Spatial indexing complete:[/bold green] {output_path.name}")
    
    return output_path
