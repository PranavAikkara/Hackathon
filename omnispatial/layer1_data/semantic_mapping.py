"""
Layer 1: Data Foundation - Semantic Mapping Module

Uses LLM (via litellm) to canonicalize ambiguous column names to standard terms.
Maps cryptic names like "attr_1" to meaningful names like "land_cover_type".
"""

import json
from typing import Any, Optional

from litellm import completion
from rich.console import Console
from config import get_settings
from .inspection import ColumnInfo, GeospatialMetadata
from dotenv import load_dotenv
load_dotenv()
console = Console()


# Standard geospatial vocabulary for column canonicalization
STANDARD_VOCABULARY = {
    # Administrative
    "name": "Entity name or label",
    "id": "Unique identifier",
    "code": "Classification or category code",
    "type": "Type or category classification",
    "status": "Current status",
    
    # Geographic
    "region": "Geographic region name",
    "district": "Administrative district",
    "state": "State or province",
    "country": "Country name",
    "city": "City or municipality",
    "village": "Village name",
    "ward": "Ward or sub-district",
    
    # Land Use
    "land_use_type": "Land use classification",
    "land_cover_type": "Land cover classification",
    "vegetation_type": "Vegetation classification",
    "crop_type": "Agricultural crop type",
    "forest_type": "Forest classification",
    
    # Measurements
    "area_sqm": "Area in square meters",
    "area_sqkm": "Area in square kilometers",
    "area_hectares": "Area in hectares",
    "perimeter_m": "Perimeter in meters",
    "length_m": "Length in meters",
    "elevation_m": "Elevation in meters",
    
    # Demographics
    "population": "Population count",
    "population_density": "Population per unit area",
    "households": "Number of households",
    
    # Infrastructure
    "road_type": "Road classification",
    "building_type": "Building classification",
    "utility_type": "Utility infrastructure type",
    
    # Temporal
    "survey_date": "Date of survey or data collection",
    "created_date": "Creation date",
    "updated_date": "Last update date",
    "year": "Reference year",
}


def _create_mapping_prompt(columns: list[ColumnInfo], context: str = "") -> str:
    """Create the LLM prompt for column mapping."""
    column_list = "\n".join([
        f"  - {col.name} ({col.dtype})"
        for col in columns
        if col.name != "geometry"
    ])
    
    vocab_list = "\n".join([
        f"  - {name}: {desc}"
        for name, desc in STANDARD_VOCABULARY.items()
    ])
    
    return f"""You are a geospatial data expert. Your task is to map ambiguous column names 
from a spatial dataset to standardized, meaningful names.

## Original Columns
{column_list}

## Standard Vocabulary (use these when applicable)
{vocab_list}

## Context
{context if context else "This is a general geospatial dataset."}

## Instructions
1. Analyze each column name and its data type
2. Map it to a standard name from the vocabulary, or create a descriptive name
3. Preserve column names that are already clear and meaningful
4. Output a JSON object mapping original names to suggested names

## Output Format (JSON only, no markdown)
{{
  "mappings": {{
    "original_column_name": {{
      "suggested_name": "standardized_name",
      "confidence": 0.0-1.0,
      "reasoning": "brief explanation"
    }}
  }},
  "overall_context": "brief description of what this dataset appears to contain"
}}

Respond with ONLY the JSON object, no additional text."""


def map_columns_with_llm(
    metadata: GeospatialMetadata,
    context: str = "",
    auto_apply: bool = False,
) -> dict[str, Any]:
    """
    Use LLM to map ambiguous column names to standard terms.
    
    Args:
        metadata: GeospatialMetadata from inspection
        context: Optional context about the dataset
        auto_apply: Whether to automatically apply high-confidence mappings
        
    Returns:
        Dictionary with column mappings and suggestions
    """
    settings = get_settings()
    
    # Filter out geometry column for mapping
    columns_to_map = [c for c in metadata.columns if c.name != "geometry"]
    
    if not columns_to_map:
        return {"mappings": {}, "overall_context": "No columns to map"}
    
    prompt = _create_mapping_prompt(columns_to_map, context)
    
    console.print("[bold yellow]Calling LLM for semantic mapping...[/bold yellow]")
    
    try:
        # Use litellm for unified LLM access
        response = completion(
            model=settings.llm.model,
            messages=[
                {
                    "role": "system",
                    "content": "You are a geospatial data expert. Respond only with valid JSON."
                },
                {
                    "role": "user", 
                    "content": prompt
                }
            ],
            temperature=settings.llm.temperature,
            max_tokens=settings.llm.max_tokens,
            api_key=settings.llm.api_key,
        )
        
        # Extract response content
        response_text = response.choices[0].message.content
        
        # Parse JSON response
        # Handle potential markdown code blocks
        if "```json" in response_text:
            response_text = response_text.split("```json")[1].split("```")[0]
        elif "```" in response_text:
            response_text = response_text.split("```")[1].split("```")[0]
        
        result = json.loads(response_text.strip())
        
        console.print("[bold green]✓ Semantic mapping complete[/bold green]")
        console.print(f"  Context: {result.get('overall_context', 'N/A')}")
        
        # Display mappings
        for original, mapping in result.get("mappings", {}).items():
            suggested = mapping.get("suggested_name", original)
            confidence = mapping.get("confidence", 0)
            
            if original != suggested:
                emoji = "✓" if confidence >= 0.8 else "?"
                console.print(f"  {emoji} {original} → {suggested} ({confidence:.0%})")
        
        # Apply high-confidence mappings if requested
        if auto_apply:
            result["applied_mappings"] = {
                original: mapping["suggested_name"]
                for original, mapping in result.get("mappings", {}).items()
                if mapping.get("confidence", 0) >= 0.8
            }
        
        return result
        
    except json.JSONDecodeError as e:
        console.print(f"[red]Failed to parse LLM response: {e}[/red]")
        return {"error": str(e), "mappings": {}}
    except Exception as e:
        console.print(f"[red]LLM mapping failed: {e}[/red]")
        return {"error": str(e), "mappings": {}}


def apply_column_mappings(
    metadata: GeospatialMetadata,
    mappings: dict[str, str],
) -> GeospatialMetadata:
    """
    Apply column name mappings to metadata.
    
    Args:
        metadata: Original GeospatialMetadata
        mappings: Dictionary of {original_name: new_name}
        
    Returns:
        Updated GeospatialMetadata with renamed columns
    """
    new_columns = []
    
    for col in metadata.columns:
        new_name = mappings.get(col.name, col.name)
        new_columns.append(ColumnInfo(
            name=new_name,
            dtype=col.dtype,
            nullable=col.nullable,
            description=col.description or f"Mapped from: {col.name}" if new_name != col.name else None,
        ))
    
    # Create new metadata with updated columns
    updated = GeospatialMetadata(
        file_path=metadata.file_path,
        file_format=metadata.file_format,
        crs=metadata.crs,
        crs_wkt=metadata.crs_wkt,
        bounds=metadata.bounds,
        geometry_type=metadata.geometry_type,
        feature_count=metadata.feature_count,
        columns=new_columns,
        width=metadata.width,
        height=metadata.height,
        band_count=metadata.band_count,
        dtype=metadata.dtype,
        nodata=metadata.nodata,
        driver=metadata.driver,
        layer_name=metadata.layer_name,
    )
    
    return updated
