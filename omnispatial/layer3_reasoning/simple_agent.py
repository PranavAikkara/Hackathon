"""
Layer 3: Intelligent Reasoning - Simple Query Agent

A simplified agent for natural language to SQL translation.
Uses litellm directly without complex LangGraph orchestration.
"""

import json
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from litellm import completion
from rich.console import Console

from config import get_settings

console = Console()


class SimpleQueryAgent:
    """
    Simple query agent that translates natural language to SQL.
    
    Workflow:
    1. Get schema from STAC catalog
    2. Generate SQL using LLM
    3. Validate and execute with DuckDB
    """
    
    def __init__(self):
        self.settings = get_settings()
    
    def get_available_datasets(self) -> list[dict]:
        """Get list of available datasets from STAC catalog."""
        from layer2_discovery.stac_catalog import STACCatalogManager
        from pathlib import Path
        import duckdb
        
        stac = STACCatalogManager(self.settings.local.stac_dir)
        items = stac.list_items()
        
        result = []
        for item_info in items:
            item = stac.get_item(item_info["id"])
            if item:
                data_asset = item.assets.get("data")
                path = data_asset.href if data_asset else None
                
                # Get columns from STAC or read from parquet file
                columns = item.properties.get("table:columns", [])
                
                if not columns and path and Path(path).exists():
                    # Read schema directly from parquet
                    try:
                        conn = duckdb.connect(":memory:")
                        schema = conn.execute(f"DESCRIBE SELECT * FROM read_parquet('{path}')").fetchall()
                        columns = [{"name": col[0], "dtype": col[1]} for col in schema]
                        conn.close()
                    except Exception as e:
                        console.print(f"[yellow]Could not read schema: {e}[/yellow]")
                
                result.append({
                    "id": item.id,
                    "title": item.properties.get("title", item.id),
                    "path": path,
                    "columns": columns,
                })
        
        return result
    
    def generate_sql(self, query: str, datasets: list[dict]) -> str:
        """Generate SQL from natural language query."""
        
        # Build detailed context about available datasets
        dataset_info = ""
        for ds in datasets:
            dataset_info += f"\nDATASET: {ds['title']}\n"
            dataset_info += f"PATH: {ds['path']}\n"
            dataset_info += "COLUMNS:\n"
            for col in ds.get("columns", []):
                col_name = col.get("name", col) if isinstance(col, dict) else col
                col_type = col.get("dtype", "unknown") if isinstance(col, dict) else "unknown"
                dataset_info += f"  - {col_name} ({col_type})\n"
        
        prompt = f"""You are a DuckDB SQL expert. Generate a SQL query for the user's request.

{dataset_info}

CRITICAL RULES:
1. Use read_parquet('path') to query parquet files - use the EXACT path shown above
2. Use ONLY the column names listed above - do NOT invent column names
3. If there's an area column like 'area_sqkm', use it directly (don't calculate with ST_Area)
4. String comparisons are CASE SENSITIVE - use ILIKE for case-insensitive matching
5. For spatial filters use: ST_Intersects, ST_Contains, ST_DWithin
6. Return ONLY the SQL query, no explanation or markdown

USER REQUEST: {query}

SQL:"""

        response = completion(
            model=self.settings.llm.model,
            messages=[
                {"role": "system", "content": "You are a SQL expert. Output only valid DuckDB SQL. No markdown."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.1,
            max_tokens=1000,
        )
        
        sql = response.choices[0].message.content.strip()
        
        # Clean up SQL (remove markdown code blocks if present)
        if sql.startswith("```"):
            sql = sql.split("```")[1]
            if sql.startswith("sql"):
                sql = sql[3:]
        sql = sql.strip()
        
        return sql
    
    def execute_sql(self, sql: str) -> list[dict]:
        """Execute SQL and return results."""
        from layer3_reasoning.duckdb_engine import DuckDBSpatialEngine
        
        engine = DuckDBSpatialEngine()
        try:
            results = engine.execute(sql)
            return results
        finally:
            engine.close()
    
    def query(self, user_query: str) -> dict:
        """
        Process a natural language query.
        
        Args:
            user_query: Natural language query
            
        Returns:
            Dictionary with SQL and results
        """
        console.print(f"\n[bold blue]Query:[/bold blue] {user_query}")
        
        # Step 1: Get available datasets
        console.print("[dim]Finding datasets...[/dim]")
        datasets = self.get_available_datasets()
        
        if not datasets:
            return {
                "status": "error",
                "error": "No datasets found. Please ingest some data first.",
            }
        
        console.print(f"[green]Found {len(datasets)} dataset(s)[/green]")
        
        # Step 2: Generate SQL
        console.print("[dim]Generating SQL...[/dim]")
        try:
            sql = self.generate_sql(user_query, datasets)
            console.print(f"\n[bold yellow]Generated SQL:[/bold yellow]")
            console.print(f"[cyan]{sql}[/cyan]\n")
        except Exception as e:
            return {
                "status": "error",
                "error": f"SQL generation failed: {e}",
            }
        
        # Step 3: Execute SQL
        console.print("[dim]Executing query...[/dim]")
        try:
            results = self.execute_sql(sql)
            console.print(f"[green]✓ Returned {len(results)} rows[/green]\n")
            
            # Display results
            if results:
                from rich.table import Table
                table = Table(title="Results")
                
                for col in list(results[0].keys())[:8]:
                    table.add_column(str(col))
                
                for row in results[:10]:
                    table.add_row(*[str(v)[:40] for v in list(row.values())[:8]])
                
                console.print(table)
                
                if len(results) > 10:
                    console.print(f"[dim]... and {len(results) - 10} more rows[/dim]")
            
            return {
                "status": "success",
                "sql": sql,
                "row_count": len(results),
                "data": results,
            }
            
        except Exception as e:
            return {
                "status": "error",
                "sql": sql,
                "error": f"Query execution failed: {e}",
            }


def create_simple_agent() -> SimpleQueryAgent:
    """Create a simple query agent."""
    return SimpleQueryAgent()
