"""
Layer 1: Data Foundation - Local Entrypoint

Run the Ingestion Vortex locally for testing and development.

Usage:
    python -m layer1_data.main --file path/to/data.shp
    python -m layer1_data.main --file data.geojson --skip-upload
    python -m layer1_data.main --test
"""

import json
import sys
import tempfile
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import get_settings
from layer1_data.reception import receive_file, detect_file_format, AzureBlobStorage
from layer1_data.inspection import inspect_file, GeospatialMetadata
from layer1_data.semantic_mapping import map_columns_with_llm, apply_column_mappings
from layer1_data.transformation import transform_file, upload_transformed_file
from layer1_data.indexing import apply_spatial_indexing

app = typer.Typer(help="Layer 1: Data Foundation - Ingestion Vortex")
console = Console()


def create_sample_geojson() -> Path:
    """Create a sample GeoJSON file for testing."""
    sample_data = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "attr_1": "Agriculture",
                    "col_2": 150.5,
                    "data_val": "Chennai",
                    "yr": 2023,
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[80.2, 13.0], [80.3, 13.0], [80.3, 13.1], [80.2, 13.1], [80.2, 13.0]]]
                }
            },
            {
                "type": "Feature",
                "properties": {
                    "attr_1": "Forest",
                    "col_2": 320.8,
                    "data_val": "Coimbatore",
                    "yr": 2023,
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[76.9, 11.0], [77.0, 11.0], [77.0, 11.1], [76.9, 11.1], [76.9, 11.0]]]
                }
            },
            {
                "type": "Feature",
                "properties": {
                    "attr_1": "Urban",
                    "col_2": 45.2,
                    "data_val": "Madurai",
                    "yr": 2023,
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[78.1, 9.9], [78.2, 9.9], [78.2, 10.0], [78.1, 10.0], [78.1, 9.9]]]
                }
            },
        ]
    }
    
    # Write to temp file
    temp_dir = Path(tempfile.gettempdir()) / "omnispatial_test"
    temp_dir.mkdir(exist_ok=True)
    
    sample_file = temp_dir / "sample_landuse.geojson"
    with open(sample_file, "w") as f:
        json.dump(sample_data, f, indent=2)
    
    console.print(f"[green]Created sample file:[/green] {sample_file}")
    return sample_file


def display_metadata(metadata: GeospatialMetadata):
    """Display metadata in a formatted table."""
    table = Table(title="Extracted Metadata")
    table.add_column("Property", style="cyan")
    table.add_column("Value", style="green")
    
    table.add_row("File", Path(metadata.file_path).name)
    table.add_row("Format", metadata.file_format.value)
    table.add_row("CRS", metadata.crs or "Unknown")
    table.add_row("Bounds", str(metadata.bounds) if metadata.bounds else "Unknown")
    
    if metadata.geometry_type:
        table.add_row("Geometry", metadata.geometry_type)
        table.add_row("Features", str(metadata.feature_count))
    
    if metadata.width:
        table.add_row("Size", f"{metadata.width}x{metadata.height}")
        table.add_row("Bands", str(metadata.band_count))
    
    console.print(table)
    
    # Display columns
    if metadata.columns:
        col_table = Table(title="Columns")
        col_table.add_column("Name", style="cyan")
        col_table.add_column("Type", style="yellow")
        
        for col in metadata.columns:
            col_table.add_row(col.name, col.dtype)
        
        console.print(col_table)


def run_ingestion_pipeline(
    file_path: Path,
    skip_upload: bool = False,
    skip_llm: bool = False,
    output_dir: Optional[Path] = None,
) -> dict:
    """
    Run the complete Ingestion Vortex pipeline.
    
    Stages:
    A. Reception - Accept and stage file
    B. Inspection - Extract metadata
    C. Semantic Mapping - LLM canonicalization
    D. Transformation - Convert to GeoParquet/COG
    E. Indexing - Spatial sorting
    F. Registration - Upload to production
    """
    results = {}
    
    console.print(Panel.fit(
        f"[bold blue]Ingestion Vortex[/bold blue]\n{file_path.name}",
        border_style="blue"
    ))
    
    # Stage A: Reception
    console.print("\n[bold]Stage A: Reception[/bold]")
    reception_result = receive_file(file_path, upload_to_staging=not skip_upload)
    results["reception"] = reception_result
    
    # Stage B: Inspection
    console.print("\n[bold]Stage B: Inspection[/bold]")
    metadata = inspect_file(file_path)
    display_metadata(metadata)
    results["metadata"] = metadata.to_dict()
    
    # Stage C: Semantic Mapping (LLM)
    if not skip_llm and metadata.columns:
        console.print("\n[bold]Stage C: Semantic Mapping[/bold]")
        try:
            mapping_result = map_columns_with_llm(
                metadata,
                context="Land use classification data from Tamil Nadu, India",
            )
            results["semantic_mapping"] = mapping_result
            
            # Apply high-confidence mappings
            if mapping_result.get("mappings"):
                applied = {
                    orig: m["suggested_name"]
                    for orig, m in mapping_result["mappings"].items()
                    if m.get("confidence", 0) >= 0.8
                }
                if applied:
                    metadata = apply_column_mappings(metadata, applied)
                    console.print(f"[green]Applied {len(applied)} column mappings[/green]")
        except Exception as e:
            console.print(f"[yellow]Semantic mapping skipped: {e}[/yellow]")
            results["semantic_mapping"] = {"error": str(e)}
    else:
        console.print("\n[bold]Stage C: Semantic Mapping[/bold] [yellow](skipped)[/yellow]")
    
    # Stage D: Transformation
    console.print("\n[bold]Stage D: Transformation[/bold]")
    output_dir = output_dir or Path(tempfile.gettempdir()) / "omnispatial_output"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    transformed_path, transformed_metadata = transform_file(
        file_path,
        output_dir=output_dir,
    )
    results["transformed_path"] = str(transformed_path)
    results["transformed_metadata"] = transformed_metadata.to_dict()
    
    # Stage E: Indexing (for vector data only)
    if transformed_path.suffix == ".parquet":
        console.print("\n[bold]Stage E: Indexing[/bold]")
        indexed_path = apply_spatial_indexing(transformed_path)
        results["indexed_path"] = str(indexed_path)
    else:
        console.print("\n[bold]Stage E: Indexing[/bold] [yellow](raster - skipped)[/yellow]")
    
    # Stage F: Registration (Upload to production)
    if not skip_upload:
        console.print("\n[bold]Stage F: Registration[/bold]")
        try:
            blob_url = upload_transformed_file(transformed_path)
            results["production_url"] = blob_url
            console.print(f"[green]Uploaded to production:[/green] {blob_url}")
        except Exception as e:
            console.print(f"[yellow]Upload skipped: {e}[/yellow]")
            results["production_url"] = None
    
    # Summary
    console.print(Panel.fit(
        "[bold green]✓ Ingestion Complete[/bold green]\n"
        f"Output: {transformed_path}",
        border_style="green"
    ))
    
    return results


@app.command()
def ingest(
    file: Path = typer.Option(None, "--file", "-f", help="Path to geospatial file"),
    test: bool = typer.Option(False, "--test", "-t", help="Run with sample data"),
    skip_upload: bool = typer.Option(False, "--skip-upload", help="Skip Azure upload"),
    skip_llm: bool = typer.Option(False, "--skip-llm", help="Skip LLM semantic mapping"),
    output_dir: Optional[Path] = typer.Option(None, "--output", "-o", help="Output directory"),
):
    """
    Run the Ingestion Vortex pipeline on a geospatial file.
    """
    if test:
        file = create_sample_geojson()
    elif file is None:
        console.print("[red]Error: Please provide --file or use --test[/red]")
        raise typer.Exit(1)
    
    if not file.exists():
        console.print(f"[red]Error: File not found: {file}[/red]")
        raise typer.Exit(1)
    
    results = run_ingestion_pipeline(
        file,
        skip_upload=skip_upload,
        skip_llm=skip_llm,
        output_dir=output_dir,
    )
    
    # Save results
    if output_dir:
        results_file = output_dir / "ingestion_results.json"
        with open(results_file, "w") as f:
            json.dump(results, f, indent=2, default=str)
        console.print(f"\nResults saved to: {results_file}")


@app.command()
def inspect(
    file: Path = typer.Argument(..., help="Path to geospatial file"),
):
    """
    Inspect a geospatial file and display metadata.
    """
    if not file.exists():
        console.print(f"[red]Error: File not found: {file}[/red]")
        raise typer.Exit(1)
    
    metadata = inspect_file(file)
    display_metadata(metadata)


@app.command()
def list_blobs(
    container: str = typer.Option("staging", help="Container to list"),
):
    """
    List blobs in Azure storage container.
    """
    try:
        storage = AzureBlobStorage()
        blobs = storage.list_blobs(container=container)
        
        if blobs:
            console.print(f"\n[bold]Blobs in {container}:[/bold]")
            for blob in blobs:
                console.print(f"  • {blob}")
        else:
            console.print(f"[yellow]No blobs in {container}[/yellow]")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


def main():
    """Main entry point."""
    app()


if __name__ == "__main__":
    main()
