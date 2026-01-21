"""
Layer 2: Context & Discovery - Local Entrypoint

Run STAC and Knowledge Graph operations locally for testing.

Usage:
    python -m layer2_discovery.main --create-catalog
    python -m layer2_discovery.main --search --bbox "80,12,81,13"
    python -m layer2_discovery.main --setup-kg
"""

import json
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import get_settings
from layer2_discovery.stac_catalog import STACCatalogManager
from layer2_discovery.knowledge_graph import (
    KnowledgeGraphManager,
    DatasetNode,
    RegionNode,
    PolicyNode,
)

app = typer.Typer(help="Layer 2: Context & Discovery")
console = Console()


@app.command()
def create_catalog():
    """Initialize the STAC catalog."""
    manager = STACCatalogManager()
    
    # Create default collections
    manager.get_or_create_collection(
        collection_id="land-use",
        title="Land Use Data",
        description="Land use classification datasets",
    )
    manager.get_or_create_collection(
        collection_id="boundaries",
        title="Administrative Boundaries",
        description="Administrative boundary datasets",
    )
    manager.get_or_create_collection(
        collection_id="satellite-imagery",
        title="Satellite Imagery",
        description="Satellite imagery and remote sensing data",
    )
    
    manager.save_catalog()
    console.print("[bold green]✓ STAC Catalog initialized[/bold green]")


@app.command()
def list_items(
    collection: Optional[str] = typer.Option(None, "--collection", "-c"),
):
    """List all items in the STAC catalog."""
    manager = STACCatalogManager()
    items = manager.list_items(collection)
    
    if not items:
        console.print("[yellow]No items found[/yellow]")
        return
    
    table = Table(title="STAC Items")
    table.add_column("ID", style="cyan")
    table.add_column("Collection", style="green")
    table.add_column("Title")
    table.add_column("Datetime")
    
    for item in items:
        table.add_row(
            item["id"],
            item["collection"],
            item.get("title", ""),
            item.get("datetime", ""),
        )
    
    console.print(table)


@app.command()
def search(
    bbox: Optional[str] = typer.Option(None, "--bbox", help="Bounding box: minx,miny,maxx,maxy"),
    collection: Optional[str] = typer.Option(None, "--collection", "-c"),
    datetime_range: Optional[str] = typer.Option(None, "--datetime", "-d", help="e.g., 2023-01-01/2023-12-31"),
):
    """Search the STAC catalog."""
    manager = STACCatalogManager()
    
    bbox_list = None
    if bbox:
        bbox_list = [float(x) for x in bbox.split(",")]
    
    collections = [collection] if collection else None
    
    items = manager.search(
        bbox=bbox_list,
        datetime_range=datetime_range,
        collections=collections,
    )
    
    if not items:
        console.print("[yellow]No matching items found[/yellow]")
        return
    
    for item in items:
        console.print(f"\n[bold cyan]{item.id}[/bold cyan]")
        console.print(f"  Title: {item.properties.get('title')}")
        console.print(f"  BBox: {item.bbox}")
        console.print(f"  CRS: {item.properties.get('crs')}")
        
        if "table:columns" in item.properties:
            console.print(f"  Columns: {len(item.properties['table:columns'])}")


@app.command()
def setup_kg():
    """Initialize the Knowledge Graph schema."""
    try:
        manager = KnowledgeGraphManager()
        
        if manager.verify_connection():
            manager.setup_schema()
            console.print("[bold green]✓ Knowledge Graph connected and schema initialized[/bold green]")
        else:
            console.print("[red]Could not connect to Neo4j[/red]")
        
        manager.close()
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        console.print("[yellow]Make sure Neo4j is running and configured in .env[/yellow]")


@app.command()
def seed_kg():
    """Seed the Knowledge Graph with sample data."""
    try:
        manager = KnowledgeGraphManager()
        
        if not manager.verify_connection():
            console.print("[red]Could not connect to Neo4j[/red]")
            return
        
        manager.setup_schema()
        
        # Create sample regions (Tamil Nadu hierarchy)
        tamil_nadu = RegionNode(
            id="state-tamil-nadu",
            name="Tamil Nadu",
            type="state",
            bbox=[76.0, 8.0, 80.5, 13.5],
        )
        manager.create_region(tamil_nadu)
        
        chennai = RegionNode(
            id="district-chennai",
            name="Chennai",
            type="district",
            parent_id="state-tamil-nadu",
            bbox=[80.0, 12.8, 80.35, 13.25],
        )
        manager.create_region(chennai)
        
        coimbatore = RegionNode(
            id="district-coimbatore",
            name="Coimbatore",
            type="district",
            parent_id="state-tamil-nadu",
            bbox=[76.6, 10.8, 77.2, 11.4],
        )
        manager.create_region(coimbatore)
        
        # Create sample policies
        land_conversion = PolicyNode(
            id="policy-land-conversion",
            name="Agricultural Land Preservation Act",
            type="land_use",
            description="Restricts conversion of agricultural land to non-agricultural purposes",
            applies_to=["agricultural"],
        )
        manager.create_policy(land_conversion)
        
        env_clearance = PolicyNode(
            id="policy-env-clearance",
            name="Environmental Clearance Requirement",
            type="environmental",
            description="Land use changes > 10 hectares require environmental clearance",
            applies_to=["large_projects"],
        )
        manager.create_policy(env_clearance)
        
        # Link policies to Tamil Nadu
        manager.link_region_to_policy("state-tamil-nadu", "policy-land-conversion")
        manager.link_region_to_policy("state-tamil-nadu", "policy-env-clearance")
        
        # Show stats
        stats = manager.get_stats()
        console.print(f"\n[bold green]Knowledge Graph seeded:[/bold green]")
        console.print(f"  Datasets: {stats['datasets']}")
        console.print(f"  Regions: {stats['regions']}")
        console.print(f"  Policies: {stats['policies']}")
        
        manager.close()
        
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@app.command()
def query_kg(
    region: Optional[str] = typer.Option(None, "--region", "-r", help="Region name to query"),
    cypher: Optional[str] = typer.Option(None, "--cypher", help="Custom Cypher query"),
):
    """Query the Knowledge Graph."""
    try:
        manager = KnowledgeGraphManager()
        
        if not manager.verify_connection():
            console.print("[red]Could not connect to Neo4j[/red]")
            return
        
        if region:
            console.print(f"\n[bold]Datasets covering {region}:[/bold]")
            datasets = manager.find_datasets_for_region(region)
            
            if datasets:
                for ds in datasets:
                    console.print(f"  • {ds['name']} ({ds['stac_id']})")
            else:
                console.print("  [yellow]No datasets found[/yellow]")
        
        elif cypher:
            console.print(f"\n[bold]Cypher query result:[/bold]")
            results = manager.query_cypher(cypher)
            
            for record in results:
                console.print(f"  {record}")
        
        else:
            # Show stats
            stats = manager.get_stats()
            console.print(f"\n[bold]Knowledge Graph Stats:[/bold]")
            console.print(f"  Datasets: {stats['datasets']}")
            console.print(f"  Regions: {stats['regions']}")
            console.print(f"  Policies: {stats['policies']}")
        
        manager.close()
        
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


def main():
    """Main entry point."""
    app()


if __name__ == "__main__":
    main()
