"""
Layer 3: Intelligent Reasoning - SedonaDB Engine (Single Node)

SedonaDB: Lightweight, Rust-based spatial SQL engine.
Replaces Apache Spark-based Sedona for local/single-node analytics.

Requirements:
- pip install "apache-sedona[db]"
- No Java/Spark required
"""

import sedonadb
import geopandas as gpd
from typing import Any
from pathlib import Path
from rich.console import Console

console = Console()


class SedonaDBSpatialEngine:
    """
    SedonaDB Spatial Engine (Single Node, Rust Backend).
    
    Features:
    - Zero-dependency (no Java/Spark)
    - Instant startup
    - Native GeoParquet support via GeoPandas
    - Full spatial SQL support (ST_* functions)
    """
    
    def __init__(self):
        """Initialize SedonaDB connection."""
        try:
            self.con = sedonadb.connect()
            self._registered_tables: set[str] = set()
            console.print("[green]SedonaDB Engine initialized (Rust Backend)[/green]")
        except ImportError as e:
            console.print("[red]SedonaDB not installed. Run: pip install 'apache-sedona[db]'[/red]")
            raise
    
    def register_parquet(self, file_path: str, table_name: str) -> bool:
        """
        Register a GeoParquet file as a SQL view.
        
        Args:
            file_path: Path to the parquet file
            table_name: Name for the SQL view
            
        Returns:
            True if successful
        """
        file_path = str(Path(file_path).resolve()).replace("\\", "/")
        
        if table_name in self._registered_tables:
            console.print(f"[yellow]Table '{table_name}' already registered[/yellow]")
            return True
        
        try:
            console.print(f"[dim]Loading GeoParquet: {file_path}[/dim]")
            
            # Load with GeoPandas (handles GeoParquet natively)
            gdf = gpd.read_parquet(file_path)
            
            # Create SedonaDB DataFrame and register as view
            df = self.con.create_data_frame(gdf)
            df.to_view(table_name)
            
            self._registered_tables.add(table_name)
            console.print(f"[green]Registered table: {table_name} ({len(gdf)} rows)[/green]")
            return True
            
        except Exception as e:
            console.print(f"[red]Failed to register {table_name}: {e}[/red]")
            return False
    
    def execute(self, sql: str) -> list[dict[str, Any]]:
        """
        Execute a Spatial SQL query.
        
        Args:
            sql: SQL query string (supports ST_* spatial functions)
            
        Returns:
            List of dictionaries representing rows
        """
        console.print(f"[bold blue]SedonaDB SQL:[/bold blue] {sql[:100]}{'...' if len(sql) > 100 else ''}")
        
        try:
            result = self.con.sql(sql)
            pdf = result.to_pandas()
            
            # Convert to list of dicts
            results = pdf.to_dict(orient="records")
            
            console.print(f"[green]Query returned {len(results)} rows[/green]")
            return results
            
        except Exception as e:
            console.print(f"[red]SedonaDB Error: {e}[/red]")
            raise
    
    def get_table_schema(self, table_name: str) -> list[dict]:
        """Get schema of a registered table."""
        try:
            result = self.con.sql(f"SELECT * FROM {table_name} LIMIT 0")
            pdf = result.to_pandas()
            return [
                {"name": col, "type": str(pdf[col].dtype)}
                for col in pdf.columns
            ]
        except Exception as e:
            console.print(f"[red]Schema error: {e}[/red]")
            return []
    
    def list_tables(self) -> list[str]:
        """Get list of registered tables."""
        return list(self._registered_tables)
    
    def close(self):
        """Close the connection."""
        # SedonaDB connections are lightweight, just clear state
        self._registered_tables.clear()
        console.print("[dim]SedonaDB session closed[/dim]")


def test_sedonadb_engine():
    """Quick test to verify SedonaDB engine works."""
    console.print("\n[bold]Testing SedonaDB Engine...[/bold]\n")
    
    try:
        engine = SedonaDBSpatialEngine()
        
        # Test with a simple query
        result = engine.execute("SELECT ST_Point(0.0, 1.0) as geom")
        console.print(f"Test result: {result}")
        
        engine.close()
        console.print("\n[green]SedonaDB Engine test passed![/green]")
        return True
        
    except Exception as e:
        console.print(f"\n[red]SedonaDB Engine test failed: {e}[/red]")
        return False


if __name__ == "__main__":
    test_sedonadb_engine()
