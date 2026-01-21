"""
Layer 3: Intelligent Reasoning - SQL Validator

Uses SQLGlot for AST parsing and validation of generated SQL queries.
Prevents SQL injection and hallucinated column names.
"""

from dataclasses import dataclass
from typing import Optional

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError
from rich.console import Console

console = Console()


@dataclass
class ValidationResult:
    """Result of SQL validation."""
    is_valid: bool
    sql: str
    normalized_sql: Optional[str] = None
    errors: list[str] = None
    warnings: list[str] = None
    tables: list[str] = None
    columns: list[str] = None
    
    def __post_init__(self):
        self.errors = self.errors or []
        self.warnings = self.warnings or []
        self.tables = self.tables or []
        self.columns = self.columns or []


class SQLValidator:
    """
    SQL Validator using SQLGlot AST parsing.
    
    Validates:
    - SQL syntax correctness
    - Column names against known schema
    - Table/function references
    - Potential SQL injection patterns
    """
    
    # Allowed SQL dialects
    ALLOWED_DIALECTS = {"duckdb", "postgres", "sqlite"}
    
    # Dangerous patterns that could indicate injection
    DANGEROUS_PATTERNS = [
        "DROP",
        "DELETE",
        "TRUNCATE",
        "ALTER",
        "CREATE",
        "INSERT",
        "UPDATE",
        "GRANT",
        "REVOKE",
        ";--",
        "/*",
        "*/",
        "EXEC",
        "EXECUTE",
    ]
    
    # Allowed functions for spatial queries
    ALLOWED_FUNCTIONS = {
        # Spatial functions
        "ST_Intersects", "ST_Contains", "ST_Within", "ST_Overlaps",
        "ST_Touches", "ST_Crosses", "ST_Distance", "ST_DWithin",
        "ST_Area", "ST_Length", "ST_Perimeter", "ST_Centroid",
        "ST_Buffer", "ST_Union", "ST_Intersection", "ST_Difference",
        "ST_GeomFromText", "ST_GeomFromWKB", "ST_AsText", "ST_AsWKB",
        "ST_AsGeoJSON", "ST_Transform", "ST_SetSRID", "ST_SRID",
        "ST_XMin", "ST_YMin", "ST_XMax", "ST_YMax",
        "ST_X", "ST_Y", "ST_Envelope", "ST_Extent",
        
        # Aggregate functions
        "COUNT", "SUM", "AVG", "MIN", "MAX", "ARRAY_AGG", "LIST",
        
        # String functions
        "LOWER", "UPPER", "TRIM", "CONCAT", "SUBSTRING", "LENGTH",
        
        # Numeric functions
        "ABS", "ROUND", "FLOOR", "CEIL", "SQRT", "POW",
        
        # Date functions
        "DATE", "YEAR", "MONTH", "DAY", "NOW", "CURRENT_DATE",
        
        # DuckDB specific
        "read_parquet", "read_csv", "read_json",
    }
    
    def __init__(self, dialect: str = "duckdb"):
        """
        Initialize the SQL Validator.
        
        Args:
            dialect: SQL dialect for parsing
        """
        if dialect not in self.ALLOWED_DIALECTS:
            raise ValueError(f"Dialect must be one of: {self.ALLOWED_DIALECTS}")
        self.dialect = dialect
    
    def parse(self, sql: str) -> tuple[Optional[exp.Expression], Optional[str]]:
        """
        Parse SQL into AST.
        
        Args:
            sql: SQL query string
            
        Returns:
            Tuple of (parsed expression, error message)
        """
        try:
            parsed = sqlglot.parse_one(sql, dialect=self.dialect)
            return parsed, None
        except ParseError as e:
            return None, str(e)
        except Exception as e:
            return None, f"Unexpected parsing error: {e}"
    
    def extract_columns(self, parsed: exp.Expression) -> list[str]:
        """Extract all column references from parsed SQL."""
        columns = []
        
        for col in parsed.find_all(exp.Column):
            col_name = col.name
            if col_name:
                columns.append(col_name)
        
        return list(set(columns))
    
    def extract_tables(self, parsed: exp.Expression) -> list[str]:
        """Extract all table references from parsed SQL."""
        tables = []
        
        for table in parsed.find_all(exp.Table):
            table_name = table.name
            if table_name:
                tables.append(table_name)
        
        return list(set(tables))
    
    def extract_functions(self, parsed: exp.Expression) -> list[str]:
        """Extract all function calls from parsed SQL."""
        functions = []
        
        for func in parsed.find_all(exp.Func):
            func_name = func.sql_name() if hasattr(func, 'sql_name') else type(func).__name__
            if func_name:
                functions.append(func_name.upper())
        
        return list(set(functions))
    
    def check_dangerous_patterns(self, sql: str) -> list[str]:
        """Check for dangerous SQL patterns."""
        warnings = []
        sql_upper = sql.upper()
        
        for pattern in self.DANGEROUS_PATTERNS:
            if pattern in sql_upper:
                warnings.append(f"Dangerous pattern detected: {pattern}")
        
        return warnings
    
    def validate_columns(
        self,
        columns: list[str],
        known_schema: dict[str, list[str]],
    ) -> list[str]:
        """
        Validate columns against known schema.
        
        Args:
            columns: List of column names used in query
            known_schema: Dict mapping table names to column lists
            
        Returns:
            List of error messages for unknown columns
        """
        errors = []
        all_known_columns = set()
        
        for table_columns in known_schema.values():
            all_known_columns.update(col.lower() for col in table_columns)
        
        # Also allow geometry column and common aliases
        all_known_columns.update(["geometry", "geom", "*"])
        
        for col in columns:
            if col.lower() not in all_known_columns:
                errors.append(f"Unknown column: {col}")
        
        return errors
    
    def validate(
        self,
        sql: str,
        known_schema: Optional[dict[str, list[str]]] = None,
        strict_functions: bool = False,
    ) -> ValidationResult:
        """
        Validate a SQL query.
        
        Args:
            sql: SQL query to validate
            known_schema: Optional schema for column validation
            strict_functions: If True, only allow listed functions
            
        Returns:
            ValidationResult with validation details
        """
        errors = []
        warnings = []
        
        # Check for dangerous patterns first
        pattern_warnings = self.check_dangerous_patterns(sql)
        if pattern_warnings:
            # These are errors, not warnings
            return ValidationResult(
                is_valid=False,
                sql=sql,
                errors=pattern_warnings,
            )
        
        # Parse the SQL
        parsed, parse_error = self.parse(sql)
        
        if parse_error:
            return ValidationResult(
                is_valid=False,
                sql=sql,
                errors=[f"Parse error: {parse_error}"],
            )
        
        # Extract components
        columns = self.extract_columns(parsed)
        tables = self.extract_tables(parsed)
        functions = self.extract_functions(parsed)
        
        # Validate columns against schema
        if known_schema:
            schema_errors = self.validate_columns(columns, known_schema)
            errors.extend(schema_errors)
        
        # Check function usage
        if strict_functions:
            for func in functions:
                if func not in self.ALLOWED_FUNCTIONS:
                    warnings.append(f"Non-standard function: {func}")
        
        # Normalize SQL for consistency
        try:
            normalized = parsed.sql(dialect=self.dialect, pretty=True)
        except Exception:
            normalized = sql
        
        is_valid = len(errors) == 0
        
        result = ValidationResult(
            is_valid=is_valid,
            sql=sql,
            normalized_sql=normalized,
            errors=errors,
            warnings=warnings,
            tables=tables,
            columns=columns,
        )
        
        if is_valid:
            console.print("[green]✓ SQL validation passed[/green]")
        else:
            console.print(f"[red]✗ SQL validation failed: {errors}[/red]")
        
        return result
    
    def validate_against_stac(
        self,
        sql: str,
        stac_columns: list[dict],
    ) -> ValidationResult:
        """
        Validate SQL against STAC table:columns metadata.
        
        Args:
            sql: SQL query to validate
            stac_columns: Column schema from STAC item properties
            
        Returns:
            ValidationResult
        """
        # Convert STAC columns to schema dict
        known_schema = {
            "data": [col["name"] for col in stac_columns]
        }
        
        return self.validate(sql, known_schema)


def validate_query(
    sql: str,
    schema: Optional[dict[str, list[str]]] = None,
) -> bool:
    """
    Quick validation function for SQL queries.
    
    Args:
        sql: SQL query to validate
        schema: Optional schema for column validation
        
    Returns:
        True if query is valid
    """
    validator = SQLValidator()
    result = validator.validate(sql, schema)
    return result.is_valid
