"""
Layer 3: Intelligent Reasoning - DuckDB Spatial Engine

Executes spatial SQL queries directly against GeoParquet files in Azure Blob Storage.
Uses DuckDB with Spatial extension for in-process, serverless analytics.
"""

from pathlib import Path
from typing import Any, Optional

import duckdb
from rich.console import Console

from config import get_settings

console = Console()


class DuckDBSpatialEngine:
    """
    DuckDB Spatial Engine for querying GeoParquet files.
    
    Features:
    - Direct query against Azure Blob Storage
    - Spatial SQL support (ST_Intersects, ST_Contains, etc.)
    - In-process execution (no server needed)
    - Columnar pruning for efficient reads
    """
    
    def __init__(self, database_path: str = ":memory:"):
        """
        Initialize the DuckDB Spatial Engine.
        
        Args:
            database_path: Path to DuckDB database (":memory:" for in-memory)
        """
        settings = get_settings()
        self.database_path = database_path or settings.duckdb.database_path
        self._conn: Optional[duckdb.DuckDBPyConnection] = None
        self._extensions_loaded = False
    
    @property
    def conn(self) -> duckdb.DuckDBPyConnection:
        """Get the DuckDB connection (lazy initialization)."""
        if self._conn is None:
            self._conn = duckdb.connect(self.database_path)
            self._load_extensions()
        return self._conn
    
    def _load_extensions(self):
        """Load required DuckDB extensions."""
        if self._extensions_loaded:
            return
        
        settings = get_settings()
        extensions = settings.duckdb.extensions
        
        for ext in extensions:
            try:
                self._conn.execute(f"INSTALL {ext};")
                self._conn.execute(f"LOAD {ext};")
                console.print(f"[green]Loaded DuckDB extension:[/green] {ext}")
            except Exception as e:
                console.print(f"[yellow]Extension {ext}: {e}[/yellow]")
        
        self._extensions_loaded = True
    
    def configure_azure(self, connection_string: Optional[str] = None):
        """
        Configure Azure Blob Storage access for DuckDB.
        
        Args:
            connection_string: Azure Storage connection string
        """
        settings = get_settings()
        conn_str = connection_string or settings.azure.connection_string
        
        # Parse connection string for DuckDB Azure extension
        # DuckDB uses Azure credential chain
        try:
            self.conn.execute(f"""
                SET azure_storage_connection_string = '{conn_str}';
            """)
            console.print("[green]Configured Azure Blob Storage access[/green]")
        except Exception as e:
            console.print(f"[yellow]Azure config note: {e}[/yellow]")
    
    def execute(self, sql: str, parameters: Optional[dict] = None) -> list[dict]:
        """
        Execute a SQL query and return results as list of dicts.
        
        Args:
            sql: SQL query string
            parameters: Optional query parameters
            
        Returns:
            List of result rows as dictionaries
        """
        try:
            if parameters:
                result = self.conn.execute(sql, parameters)
            else:
                result = self.conn.execute(sql)
            
            columns = [desc[0] for desc in result.description or []]
            rows = result.fetchall()
            
            return [dict(zip(columns, row)) for row in rows]
            
        except Exception as e:
            console.print(f"[red]Query execution error: {e}[/red]")
            raise
    
    def execute_df(self, sql: str, parameters: Optional[dict] = None):
        """
        Execute a SQL query and return results as pandas DataFrame.
        
        Args:
            sql: SQL query string
            parameters: Optional query parameters
            
        Returns:
            pandas DataFrame with results
        """
        if parameters:
            result = self.conn.execute(sql, parameters)
        else:
            result = self.conn.execute(sql)
        
        return result.fetchdf()
    
    def query_geoparquet(
        self,
        file_path: str,
        columns: Optional[list[str]] = None,
        where_clause: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> list[dict]:
        """
        Query a GeoParquet file with optional column selection and filtering.
        
        Args:
            file_path: Path or URL to GeoParquet file
            columns: List of columns to select (all if None)
            where_clause: SQL WHERE clause (without 'WHERE')
            limit: Maximum rows to return
            
        Returns:
            Query results as list of dicts
        """
        # Build column selection
        select_cols = ", ".join(columns) if columns else "*"
        
        # Build query
        sql = f"SELECT {select_cols} FROM read_parquet('{file_path}')"
        
        if where_clause:
            sql += f" WHERE {where_clause}"
        
        if limit:
            sql += f" LIMIT {limit}"
        
        console.print(f"[blue]Executing:[/blue] {sql[:100]}...")
        
        return self.execute(sql)
    
    def spatial_query(
        self,
        file_path: str,
        geometry_column: str = "geometry",
        bbox: Optional[list[float]] = None,
        intersects_wkt: Optional[str] = None,
        columns: Optional[list[str]] = None,
        additional_filter: Optional[str] = None,
        limit: Optional[int] = 1000,
    ) -> list[dict]:
        """
        Execute a spatial query on a GeoParquet file.
        
        Args:
            file_path: Path or URL to GeoParquet file
            geometry_column: Name of the geometry column
            bbox: Bounding box filter [minx, miny, maxx, maxy]
            intersects_wkt: WKT geometry to intersect with
            columns: Columns to select
            additional_filter: Additional SQL WHERE conditions
            limit: Maximum rows
            
        Returns:
            Query results
        """
        # Build column selection
        if columns:
            select_cols = ", ".join(columns)
            if geometry_column not in columns:
                select_cols = f"{geometry_column}, {select_cols}"
        else:
            select_cols = "*"
        
        # Build WHERE clauses
        where_parts = []
        
        if bbox:
            minx, miny, maxx, maxy = bbox
            bbox_wkt = f"POLYGON(({minx} {miny}, {maxx} {miny}, {maxx} {maxy}, {minx} {maxy}, {minx} {miny}))"
            where_parts.append(
                f"ST_Intersects({geometry_column}, ST_GeomFromText('{bbox_wkt}'))"
            )
        
        if intersects_wkt:
            where_parts.append(
                f"ST_Intersects({geometry_column}, ST_GeomFromText('{intersects_wkt}'))"
            )
        
        if additional_filter:
            where_parts.append(f"({additional_filter})")
        
        # Build query
        sql = f"SELECT {select_cols} FROM read_parquet('{file_path}')"
        
        if where_parts:
            sql += " WHERE " + " AND ".join(where_parts)
        
        if limit:
            sql += f" LIMIT {limit}"
        
        console.print(f"[blue]Spatial query:[/blue]")
        console.print(f"  {sql[:150]}...")
        
        return self.execute(sql)
    
    def get_table_schema(self, file_path: str) -> list[dict]:
        """
        Get the schema of a parquet file.
        
        Args:
            file_path: Path to parquet file
            
        Returns:
            List of column definitions with name and type
        """
        sql = f"DESCRIBE SELECT * FROM read_parquet('{file_path}')"
        result = self.execute(sql)
        
        return [
            {"name": row.get("column_name"), "type": row.get("column_type")}
            for row in result
        ]
    
    def get_bounds(self, file_path: str, geometry_column: str = "geometry") -> dict:
        """
        Get the bounding box of all geometries in a file.
        
        Args:
            file_path: Path to GeoParquet file
            geometry_column: Name of geometry column
            
        Returns:
            Dictionary with minx, miny, maxx, maxy
        """
        sql = f"""
        SELECT 
            MIN(ST_XMin({geometry_column})) as minx,
            MIN(ST_YMin({geometry_column})) as miny,
            MAX(ST_XMax({geometry_column})) as maxx,
            MAX(ST_YMax({geometry_column})) as maxy
        FROM read_parquet('{file_path}')
        """
        result = self.execute(sql)
        return result[0] if result else {}
    
    def to_geojson(self, results: list[dict], geometry_column: str = "geometry") -> dict:
        """
        Convert query results to GeoJSON FeatureCollection.
        
        Args:
            results: Query results from execute()
            geometry_column: Name of geometry column
            
        Returns:
            GeoJSON FeatureCollection
        """
        import json
        
        features = []
        for row in results:
            geom = row.pop(geometry_column, None)
            
            # Convert WKB/WKT to GeoJSON if needed
            if isinstance(geom, (bytes, bytearray)):
                # WKB - convert using shapely
                try:
                    from shapely import wkb
                    from shapely.geometry import mapping
                    geom = mapping(wkb.loads(geom))
                except Exception:
                    geom = None
            elif isinstance(geom, str):
                # WKT - convert using shapely
                try:
                    from shapely import wkt
                    from shapely.geometry import mapping
                    geom = mapping(wkt.loads(geom))
                except Exception:
                    geom = None
            
            features.append({
                "type": "Feature",
                "geometry": geom,
                "properties": row,
            })
        
        return {
            "type": "FeatureCollection",
            "features": features,
        }
    
    def close(self):
        """Close the DuckDB connection."""
        if self._conn:
            self._conn.close()
            self._conn = None
            self._extensions_loaded = False
