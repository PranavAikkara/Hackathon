"""
OmniSpatial - Local Development Entry Point

Run the complete spatial data pipeline locally:
1. Ingest any file format (shp, geojson, tiff, kml, csv)
2. Convert to GeoParquet (vector) or COG (raster)
3. Save to local ./data/output/ directory
4. Register in local STAC catalog
5. Query with DuckDB from local files

Usage:
    python main.py ingest path/to/data.shp
    python main.py ingest path/to/data.geojson --output ./my_output
    python main.py query "Show agricultural land in Chennai"
    python main.py search --bbox "80,12,81,13"
    python main.py serve
"""

import json
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

# Ensure project is in path
sys.path.insert(0, str(Path(__file__).parent))

from config import get_settings

app = typer.Typer(
    name="omnispatial",
    help="OmniSpatial - Unified Spatial Reasoning Engine (Local Mode)",
)
console = Console()

# Default local directories
DEFAULT_DATA_DIR = Path("./data")
DEFAULT_OUTPUT_DIR = DEFAULT_DATA_DIR / "output"
DEFAULT_STAC_DIR = DEFAULT_DATA_DIR / "stac_catalog"


def ensure_local_dirs():
    """Create local data directories if they don't exist."""
    DEFAULT_DATA_DIR.mkdir(exist_ok=True)
    DEFAULT_OUTPUT_DIR.mkdir(exist_ok=True)
    DEFAULT_STAC_DIR.mkdir(exist_ok=True)


@app.command()
def ingest(
    file_path: Path = typer.Argument(..., help="Path to geospatial file"),
    output_dir: Optional[Path] = typer.Option(None, "--output", "-o", help="Output directory"),
    collection: str = typer.Option("datasets", "--collection", "-c", help="STAC collection ID"),
    skip_llm: bool = typer.Option(False, "--skip-llm", help="Skip LLM semantic mapping"),
    no_index: bool = typer.Option(False, "--no-index", help="Skip spatial indexing"),
):
    """
    Ingest a geospatial file and convert to GeoParquet.
    
    Accepts: .shp, .geojson, .json, .tiff, .tif, .kml, .csv, .gpkg, .parquet
    """
    from layer1_data.reception import receive_file, detect_file_format
    from layer1_data.inspection import inspect_file
    from layer1_data.transformation import transform_file
    from layer1_data.indexing import apply_spatial_indexing
    from layer1_data.semantic_mapping import map_columns_with_llm, apply_column_mappings
    from layer2_discovery.stac_catalog import STACCatalogManager
    
    ensure_local_dirs()
    output_dir = output_dir or DEFAULT_OUTPUT_DIR
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    if not file_path.exists():
        console.print(f"[red]Error: File not found: {file_path}[/red]")
        raise typer.Exit(1)
    
    console.print(Panel.fit(
        f"[bold blue]OmniSpatial Ingestion[/bold blue]\n"
        f"Input: {file_path.name}\n"
        f"Output: {output_dir}",
        border_style="blue"
    ))
    
    # Step 1: Detect format
    file_format = detect_file_format(file_path)
    console.print(f"\n[bold]Step 1: Format Detection[/bold]")
    console.print(f"  Detected: {file_format.value}")
    
    # Step 2: Inspect metadata
    console.print(f"\n[bold]Step 2: Metadata Extraction[/bold]")
    metadata = inspect_file(file_path)
    console.print(f"  CRS: {metadata.crs}")
    console.print(f"  Bounds: {metadata.bounds}")
    if metadata.columns:
        console.print(f"  Columns: {len(metadata.columns)}")
    
    # Step 3: Semantic mapping (optional)
    if not skip_llm and metadata.columns:
        console.print(f"\n[bold]Step 3: Semantic Mapping[/bold]")
        try:
            mapping_result = map_columns_with_llm(metadata)
            if mapping_result.get("mappings"):
                applied = {
                    orig: m["suggested_name"]
                    for orig, m in mapping_result["mappings"].items()
                    if m.get("confidence", 0) >= 0.8
                }
                if applied:
                    metadata = apply_column_mappings(metadata, applied)
                    console.print(f"  [green]Applied {len(applied)} mappings[/green]")
        except Exception as e:
            console.print(f"  [yellow]Skipped: {e}[/yellow]")
    else:
        console.print(f"\n[bold]Step 3: Semantic Mapping[/bold] [dim](skipped)[/dim]")
    
    # Step 4: Transform to GeoParquet/COG
    console.print(f"\n[bold]Step 4: Transformation[/bold]")
    transformed_path, transformed_metadata = transform_file(file_path, output_dir)
    console.print(f"  Output: {transformed_path.name}")
    console.print(f"  Size: {transformed_path.stat().st_size / 1024:.1f} KB")
    
    # Step 5: Spatial indexing (for vector data)
    if not no_index and transformed_path.suffix == ".parquet":
        console.print(f"\n[bold]Step 5: Spatial Indexing[/bold]")
        apply_spatial_indexing(transformed_path)
        console.print(f"  [green]Hilbert + S2 indexing complete[/green]")
    else:
        console.print(f"\n[bold]Step 5: Spatial Indexing[/bold] [dim](skipped)[/dim]")
    
    # Step 6: Register in STAC
    console.print(f"\n[bold]Step 6: STAC Registration[/bold]")
    stac = STACCatalogManager(str(DEFAULT_STAC_DIR))
    item = stac.create_item_from_metadata(
        metadata=transformed_metadata.to_dict(),
        asset_href=str(transformed_path.absolute()),
        collection_id=collection,
    )
    stac.save_catalog()
    console.print(f"  STAC Item ID: {item.id}")
    
    # Summary
    console.print(Panel.fit(
        f"[bold green]✓ Ingestion Complete[/bold green]\n\n"
        f"GeoParquet: [cyan]{transformed_path}[/cyan]\n"
        f"STAC Item: [cyan]{item.id}[/cyan]",
        border_style="green"
    ))
    
    return {"path": str(transformed_path), "stac_id": item.id}


@app.command()
def query(
    text: str = typer.Argument(..., help="Natural language query"),
):
    """
    Query data using natural language.
    
    Example: python main.py query "Show all districts with area > 1000 sq km"
    """
    from layer3_reasoning.simple_agent import create_simple_agent
    
    agent = create_simple_agent()
    result = agent.query(text)
    
    if result.get("status") == "error":
        console.print(f"[red]Error: {result.get('error')}[/red]")


@app.command()
def sql(
    query: str = typer.Argument(..., help="SQL query to execute"),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Output file"),
):
    """
    Execute SQL directly against local GeoParquet files.
    
    Example: python main.py sql "SELECT * FROM read_parquet('./data/output/data.parquet') LIMIT 10"
    """
    from layer3_reasoning.duckdb_engine import DuckDBSpatialEngine
    
    engine = DuckDBSpatialEngine()
    
    try:
        results = engine.execute(query)
        console.print(f"\n[green]✓ Query executed: {len(results)} rows[/green]\n")
        
        if output:
            with open(output, "w") as f:
                json.dump(results, f, indent=2, default=str)
            console.print(f"Saved to: {output}")
        else:
            # Display results
            if results:
                table = Table(title="Results")
                for col in list(results[0].keys())[:8]:  # Limit columns
                    table.add_column(str(col))
                
                for row in results[:10]:  # Limit rows
                    table.add_row(*[str(v)[:30] for v in list(row.values())[:8]])
                
                console.print(table)
                
                if len(results) > 10:
                    console.print(f"[dim]... and {len(results) - 10} more rows[/dim]")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
    finally:
        engine.close()


@app.command()
def search(
    bbox: Optional[str] = typer.Option(None, "--bbox", "-b", help="Bounding box: minx,miny,maxx,maxy"),
    collection: Optional[str] = typer.Option(None, "--collection", "-c", help="Collection ID"),
):
    """
    Search the local STAC catalog for datasets.
    """
    from layer2_discovery.stac_catalog import STACCatalogManager
    
    ensure_local_dirs()
    stac = STACCatalogManager(str(DEFAULT_STAC_DIR))
    
    bbox_list = [float(x) for x in bbox.split(",")] if bbox else None
    collections = [collection] if collection else None
    
    items = stac.search(bbox=bbox_list, collections=collections)
    
    if not items:
        console.print("[yellow]No datasets found[/yellow]")
        return
    
    table = Table(title=f"Found {len(items)} datasets")
    table.add_column("ID", style="cyan")
    table.add_column("Title")
    table.add_column("Format")
    table.add_column("Path")
    
    for item in items:
        asset = item.assets.get("data")
        table.add_row(
            item.id,
            item.properties.get("title", "")[:30],
            item.properties.get("file_format", ""),
            str(Path(asset.href).name) if asset else "",
        )
    
    console.print(table)


@app.command()
def list_data():
    """List all ingested datasets."""
    from layer2_discovery.stac_catalog import STACCatalogManager
    
    ensure_local_dirs()
    stac = STACCatalogManager(str(DEFAULT_STAC_DIR))
    items = stac.list_items()
    
    if not items:
        console.print("[yellow]No datasets found. Run 'ingest' first.[/yellow]")
        return
    
    table = Table(title="Ingested Datasets")
    table.add_column("ID", style="cyan")
    table.add_column("Collection")
    table.add_column("Title")
    
    for item in items:
        table.add_row(item["id"], item.get("collection", ""), item.get("title", ""))
    
    console.print(table)


@app.command()
def serve(
    port: int = typer.Option(8000, "--port", "-p", help="Port to run on"),
    host: str = typer.Option("127.0.0.1", "--host", "-h", help="Host to bind to"),
):
    """
    Start the FastAPI server for REST API access.
    """
    import uvicorn
    
    console.print(Panel.fit(
        f"[bold blue]OmniSpatial API Server[/bold blue]\n\n"
        f"URL: http://{host}:{port}\n"
        f"Docs: http://{host}:{port}/docs",
        border_style="blue"
    ))
    
    uvicorn.run("layer4_interface.api:app", host=host, port=port, reload=True)


@app.command()
def test():
    """
    Run a quick test with sample data.
    """
    import tempfile
    
    console.print("[bold]Creating sample GeoJSON...[/bold]")
    
    sample_data = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "Chennai", "type": "Agriculture", "area_sqkm": 150.5},
                "geometry": {"type": "Polygon", "coordinates": [[[80.2, 13.0], [80.3, 13.0], [80.3, 13.1], [80.2, 13.1], [80.2, 13.0]]]}
            },
            {
                "type": "Feature", 
                "properties": {"name": "Coimbatore", "type": "Forest", "area_sqkm": 320.8},
                "geometry": {"type": "Polygon", "coordinates": [[[76.9, 11.0], [77.0, 11.0], [77.0, 11.1], [76.9, 11.1], [76.9, 11.0]]]}
            },
        ]
    }
    
    # Save sample file
    ensure_local_dirs()
    sample_file = DEFAULT_DATA_DIR / "sample_landuse.geojson"
    with open(sample_file, "w") as f:
        json.dump(sample_data, f, indent=2)
    
    console.print(f"  Created: {sample_file}\n")
    
    # Run ingestion
    console.print("[bold]Running ingestion pipeline...[/bold]\n")
    
    # Import and run directly
    from layer1_data.inspection import inspect_file
    from layer1_data.transformation import transform_file
    from layer1_data.indexing import apply_spatial_indexing
    from layer2_discovery.stac_catalog import STACCatalogManager
    
    # Inspect
    metadata = inspect_file(sample_file)
    
    # Transform
    output_path, _ = transform_file(sample_file, DEFAULT_OUTPUT_DIR)
    
    # Index
    apply_spatial_indexing(output_path)
    
    # Register
    stac = STACCatalogManager(str(DEFAULT_STAC_DIR))
    stac.create_item_from_metadata(
        metadata=metadata.to_dict(),
        asset_href=str(output_path.absolute()),
    )
    stac.save_catalog()
    
    console.print(Panel.fit(
        f"[bold green]✓ Test Complete![/bold green]\n\n"
        f"GeoParquet: [cyan]{output_path}[/cyan]\n\n"
        f"Try these commands:\n"
        f"  python main.py list-data\n"
        f"  python main.py sql \"SELECT * FROM read_parquet('{output_path}')\"",
        border_style="green"
    ))


def main():
    """Main entry point."""
    app()


if __name__ == "__main__":
    main()
