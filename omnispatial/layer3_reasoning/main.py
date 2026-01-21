"""
Layer 3: Intelligent Reasoning - Local Entrypoint

Run the LangGraph agent and DuckDB queries locally for testing.

Usage:
    python -m layer3_reasoning.main --query "Show agricultural land in Chennai"
    python -m layer3_reasoning.main --chat
    python -m layer3_reasoning.main --sql "SELECT * FROM ..." --validate
"""

import json
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import get_settings

app = typer.Typer(help="Layer 3: Intelligent Reasoning")
console = Console()


@app.command()
def query(
    text: str = typer.Argument(..., help="Natural language query"),
):
    """
    Process a spatial query through the LangGraph agent.
    """
    from layer3_reasoning.agent import create_agent
    
    agent = create_agent()
    result = agent.query(text)
    
    if result.get("data"):
        console.print("\n[bold]Query Results:[/bold]")
        if isinstance(result["data"], list):
            console.print(f"  {len(result['data'])} rows returned")


@app.command()
def chat():
    """
    Start an interactive chat session with the agent.
    """
    from layer3_reasoning.agent import create_agent
    
    agent = create_agent()
    agent.chat()


@app.command()
def validate(
    sql: str = typer.Argument(..., help="SQL query to validate"),
    schema: Optional[str] = typer.Option(None, "--schema", "-s", help="JSON schema file"),
):
    """
    Validate a SQL query using SQLGlot.
    """
    from layer3_reasoning.sql_validator import SQLValidator
    
    known_schema = None
    if schema:
        with open(schema) as f:
            schema_data = json.load(f)
            known_schema = {"data": [col["name"] for col in schema_data]}
    
    validator = SQLValidator()
    result = validator.validate(sql, known_schema)
    
    console.print(f"\n[bold]Validation Result:[/bold]")
    console.print(f"  Valid: {'✓' if result.is_valid else '✗'}")
    
    if result.errors:
        console.print(f"  [red]Errors:[/red]")
        for err in result.errors:
            console.print(f"    - {err}")
    
    if result.warnings:
        console.print(f"  [yellow]Warnings:[/yellow]")
        for warn in result.warnings:
            console.print(f"    - {warn}")
    
    if result.columns:
        console.print(f"  Columns used: {', '.join(result.columns)}")
    
    if result.normalized_sql:
        console.print(f"\n[bold]Normalized SQL:[/bold]")
        console.print(result.normalized_sql)


@app.command()
def execute(
    sql: str = typer.Argument(..., help="SQL query to execute"),
    output: Optional[str] = typer.Option(None, "--output", "-o", help="Output file"),
    format: str = typer.Option("json", "--format", "-f", help="Output format: json or geojson"),
):
    """
    Execute a SQL query with DuckDB.
    """
    from layer3_reasoning.duckdb_engine import DuckDBSpatialEngine
    
    engine = DuckDBSpatialEngine()
    
    try:
        results = engine.execute(sql)
        
        console.print(f"\n[bold green]Query executed successfully[/bold green]")
        console.print(f"  Rows returned: {len(results)}")
        
        if format == "geojson":
            output_data = engine.to_geojson(results)
        else:
            output_data = {"data": results}
        
        if output:
            with open(output, "w") as f:
                json.dump(output_data, f, indent=2, default=str)
            console.print(f"  Saved to: {output}")
        else:
            # Display first few rows
            if results:
                table = Table(title="Results (first 5 rows)")
                for col in results[0].keys():
                    table.add_column(str(col))
                
                for row in results[:5]:
                    table.add_row(*[str(v)[:50] for v in row.values()])
                
                console.print(table)
        
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
    finally:
        engine.close()


@app.command()
def test_duckdb():
    """
    Test DuckDB spatial extension.
    """
    from layer3_reasoning.duckdb_engine import DuckDBSpatialEngine
    
    engine = DuckDBSpatialEngine()
    
    # Test spatial functions
    test_queries = [
        ("Version", "SELECT version()"),
        ("Spatial test", "SELECT ST_Point(80.2, 13.0) as point"),
        ("Geometry WKT", "SELECT ST_AsText(ST_Point(80.2, 13.0))"),
    ]
    
    console.print("[bold]DuckDB Spatial Tests:[/bold]\n")
    
    for name, query in test_queries:
        try:
            result = engine.execute(query)
            console.print(f"[green]✓[/green] {name}: {result[0] if result else 'OK'}")
        except Exception as e:
            console.print(f"[red]✗[/red] {name}: {e}")
    
    engine.close()


@app.command()
def query_file(
    file: Path = typer.Argument(..., help="Path to GeoParquet file"),
    columns: Optional[str] = typer.Option(None, "--columns", "-c", help="Columns to select"),
    where: Optional[str] = typer.Option(None, "--where", "-w", help="WHERE clause"),
    limit: int = typer.Option(10, "--limit", "-l", help="Row limit"),
    bbox: Optional[str] = typer.Option(None, "--bbox", help="Bounding box: minx,miny,maxx,maxy"),
):
    """
    Query a GeoParquet file directly.
    """
    from layer3_reasoning.duckdb_engine import DuckDBSpatialEngine
    
    engine = DuckDBSpatialEngine()
    
    try:
        cols = columns.split(",") if columns else None
        bbox_list = [float(x) for x in bbox.split(",")] if bbox else None
        
        if bbox_list:
            results = engine.spatial_query(
                str(file),
                bbox=bbox_list,
                columns=cols,
                additional_filter=where,
                limit=limit,
            )
        else:
            results = engine.query_geoparquet(
                str(file),
                columns=cols,
                where_clause=where,
                limit=limit,
            )
        
        console.print(f"\n[bold]Results ({len(results)} rows):[/bold]")
        
        if results:
            table = Table()
            for col in results[0].keys():
                table.add_column(str(col))
            
            for row in results:
                table.add_row(*[str(v)[:40] for v in row.values()])
            
            console.print(table)
        
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
    finally:
        engine.close()


def main():
    """Main entry point."""
    app()


if __name__ == "__main__":
    main()
