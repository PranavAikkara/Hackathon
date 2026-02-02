"""
SedonaDB (Single-Node) Test Script

Tests the Rust-based SedonaDB engine with GeoParquet files.
Run this standalone before integrating into the main codebase.
"""

import sedonadb
from rich.console import Console
from rich.table import Table
import time

console = Console()

# Path to test parquet file
PARQUET_PATH = "D:/hackathon/omnispatial/data/output/d02_fmb.parquet"
TABLE_NAME = "d02_fmb"


def run_tests():
    console.print("\n[bold cyan]═══════════════════════════════════════════[/bold cyan]")
    console.print("[bold cyan]   SedonaDB (Single-Node) Test Suite       [/bold cyan]")
    console.print("[bold cyan]═══════════════════════════════════════════[/bold cyan]\n")
    
    # Step 1: Connect to SedonaDB
    console.print("[bold]Step 1: Connecting to SedonaDB...[/bold]")
    start = time.time()
    try:
        con = sedonadb.connect()
        console.print(f"[green]OK[/green] Connected in {time.time() - start:.3f}s\n")
    except Exception as e:
        console.print(f"[red]FAILED:[/red] {e}")
        return False
    
    # Step 2: Register Parquet file as table
    console.print(f"[bold]Step 2: Registering GeoParquet...[/bold]")
    console.print(f"  File: {PARQUET_PATH}")
    start = time.time()
    try:
        # Load with GeoPandas
        import geopandas as gpd
        gdf = gpd.read_parquet(PARQUET_PATH)
        console.print(f"  Loaded {len(gdf)} rows with GeoPandas")
        
        # Create SedonaDB DataFrame
        df = con.create_data_frame(gdf)
        
        # Register as SQL view using to_view()
        df.to_view(TABLE_NAME)
        
        console.print(f"[green]OK[/green] Registered as '{TABLE_NAME}' in {time.time() - start:.3f}s\n")
    except Exception as e:
        console.print(f"[red]FAILED:[/red] {e}")
        import traceback
        traceback.print_exc()
        return False
    
    # Step 3: Run Test Queries
    console.print("[bold]Step 3: Running Test Queries...[/bold]\n")
    
    tests = [
        {
            "name": "Query 1: Basic SELECT with LIMIT",
            "sql": f"SELECT * FROM {TABLE_NAME} LIMIT 5",
        },
        {
            "name": "Query 2: COUNT aggregation",
            "sql": f"SELECT COUNT(*) as total_features FROM {TABLE_NAME}",
        },
        {
            "name": "Query 3: Spatial Function (Geometry Type)",
            "sql": f"SELECT ST_GeometryType(geometry) as geom_type, COUNT(*) as count FROM {TABLE_NAME} GROUP BY ST_GeometryType(geometry) LIMIT 10",
        },
    ]
    
    all_passed = True
    
    for i, test in enumerate(tests, 1):
        console.print(f"[bold yellow]{test['name']}[/bold yellow]")
        console.print(f"  SQL: [dim]{test['sql']}[/dim]")
        
        start = time.time()
        try:
            result = con.sql(test["sql"])
            pdf = result.to_pandas()
            elapsed = time.time() - start
            
            console.print(f"  [green]PASSED[/green] ({len(pdf)} rows, {elapsed:.3f}s)")
            
            # Show sample results
            if len(pdf) > 0:
                table = Table(show_header=True, header_style="bold magenta")
                for col in pdf.columns[:6]:  # Limit columns displayed
                    table.add_column(str(col))
                for _, row in pdf.head(5).iterrows():
                    table.add_row(*[str(v)[:50] for v in row.values[:6]])
                console.print(table)
            console.print()
            
        except Exception as e:
            console.print(f"  [red]FAILED:[/red] {e}\n")
            all_passed = False
    
    # Summary
    console.print("[bold cyan]═══════════════════════════════════════════[/bold cyan]")
    if all_passed:
        console.print("[bold green]ALL TESTS PASSED![/bold green]")
        console.print("SedonaDB is ready for integration.")
    else:
        console.print("[bold red]SOME TESTS FAILED[/bold red]")
        console.print("Review errors above before integrating.")
    console.print("[bold cyan]═══════════════════════════════════════════[/bold cyan]\n")
    
    return all_passed


if __name__ == "__main__":
    run_tests()
