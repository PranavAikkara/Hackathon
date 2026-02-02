"""
Layer 2: Context & Discovery - STAC Catalog Module

Creates and manages STAC (SpatioTemporal Asset Catalog) items for the Data Lakehouse.
Provides search API for dataset discovery.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import pystac
from pystac import Asset, Catalog, Collection, Item, MediaType
from pystac.extensions.table import TableExtension
from rich.console import Console

from config import get_settings

console = Console()


class STACCatalogManager:
    """
    Manages the OmniSpatial STAC Catalog.
    
    Provides methods to create, search, and manage STAC items
    for GeoParquet and COG assets stored in Azure Blob Storage.
    """
    
    def __init__(self, catalog_path: Optional[str] = None):
        """
        Initialize the STAC Catalog Manager.
        
        Args:
            catalog_path: Path to local catalog directory (uses settings if None)
        """
        settings = get_settings()
        self.catalog_path = Path(catalog_path or settings.stac.local_catalog_path)
        self.catalog_path.mkdir(parents=True, exist_ok=True)
        
        self.catalog_id = settings.stac.catalog_id
        self.catalog_title = settings.stac.catalog_title
        self.catalog_description = settings.stac.catalog_description
        
        self._catalog: Optional[Catalog] = None
    
    @property
    def catalog(self) -> Catalog:
        """Get or create the root catalog."""
        if self._catalog is None:
            catalog_file = self.catalog_path / "catalog.json"
            
            if catalog_file.exists():
                self._catalog = Catalog.from_file(str(catalog_file))
                console.print(f"[green]Loaded existing catalog:[/green] {self.catalog_id}")
            else:
                self._catalog = Catalog(
                    id=self.catalog_id,
                    title=self.catalog_title,
                    description=self.catalog_description,
                )
                console.print(f"[green]Created new catalog:[/green] {self.catalog_id}")
        
        return self._catalog
    
    def save_catalog(self):
        """Save the catalog to disk."""
        self.catalog.normalize_and_save(
            str(self.catalog_path),
            catalog_type=pystac.CatalogType.SELF_CONTAINED,
        )
        console.print(f"[green]Saved catalog to:[/green] {self.catalog_path}")
    
    def get_or_create_collection(
        self,
        collection_id: str,
        title: str,
        description: str,
        spatial_extent: Optional[list[float]] = None,
        temporal_extent: Optional[list[datetime]] = None,
    ) -> Collection:
        """
        Get an existing collection or create a new one.
        
        Args:
            collection_id: Unique identifier for the collection
            title: Human-readable title
            description: Collection description
            spatial_extent: [minx, miny, maxx, maxy] in WGS84
            temporal_extent: [start_datetime, end_datetime]
            
        Returns:
            STAC Collection
        """
        # Try to get existing collection
        try:
            collection = self.catalog.get_child(collection_id)
            if collection is not None:
                return collection
        except Exception:
            pass
        
        # Create new collection
        spatial_extent = spatial_extent or [-180, -90, 180, 90]
        temporal_extent = temporal_extent or [datetime(2000, 1, 1, tzinfo=timezone.utc), None]
        
        extent = pystac.Extent(
            spatial=pystac.SpatialExtent(bboxes=[spatial_extent]),
            temporal=pystac.TemporalExtent(intervals=[temporal_extent]),
        )
        
        collection = Collection(
            id=collection_id,
            title=title,
            description=description,
            extent=extent,
        )
        
        self.catalog.add_child(collection)
        console.print(f"[green]Created collection:[/green] {collection_id}")
        
        return collection
    
    def create_stac_item(
        self,
        item_id: str,
        geometry: dict,
        bbox: list[float],
        properties: dict,
        asset_href: str,
        asset_type: str = "application/vnd.apache.parquet",
        collection_id: str = "datasets",
        column_schema: Optional[list[dict]] = None,
        datetime_value: Optional[datetime] = None,
    ) -> Item:
        """
        Create a new STAC item for a geospatial asset.
        
        Args:
            item_id: Unique identifier for the item
            geometry: GeoJSON geometry (usually the bounding box polygon)
            bbox: Bounding box [minx, miny, maxx, maxy]
            properties: Additional properties (title, description, etc.)
            asset_href: URL/path to the asset (Azure Blob URL or local path)
            asset_type: MIME type of the asset
            collection_id: Collection to add the item to
            column_schema: List of column definitions for table extension
            datetime_value: Datetime for the item (uses now if None)
            
        Returns:
            STAC Item
        """
        # Set datetime
        if datetime_value is None:
            datetime_value = datetime.now(timezone.utc)
        
        # Create base properties
        item_properties = {
            "datetime": datetime_value.isoformat(),
            **properties,
        }
        
        # Create item
        item = Item(
            id=item_id,
            geometry=geometry,
            bbox=bbox,
            datetime=datetime_value,
            properties=item_properties,
        )
        
        # Add asset
        asset_roles = ["data"]
        if asset_type == "application/vnd.apache.parquet":
            asset_roles.append("geoparquet")
        elif asset_type == "image/tiff":
            asset_roles.append("cog")
        
        item.add_asset(
            "data",
            Asset(
                href=asset_href,
                media_type=asset_type,
                roles=asset_roles,
                title=properties.get("title", item_id),
            )
        )
        
        # Add table extension for column schema
        if column_schema and asset_type == "application/vnd.apache.parquet":
            item.stac_extensions.append(
                "https://stac-extensions.github.io/table/v1.2.0/schema.json"
            )
            item.properties["table:columns"] = column_schema
        
        # Add to collection
        collection = self.get_or_create_collection(
            collection_id=collection_id,
            title=collection_id.replace("-", " ").title(),
            description=f"Collection: {collection_id}",
        )
        collection.add_item(item)
        
        console.print(f"[green]Created STAC item:[/green] {item_id}")
        
        return item
    
    def create_item_from_metadata(
        self,
        metadata: dict,
        asset_href: str,
        item_id: Optional[str] = None,
        collection_id: str = "datasets",
        additional_properties: Optional[dict] = None,
    ) -> Item:
        """
        Create a STAC item from GeospatialMetadata dictionary.
        
        Args:
            metadata: Metadata dict from inspection module
            asset_href: URL/path to the asset
            item_id: Unique ID (auto-generated if None)
            collection_id: Collection to add to
            additional_properties: Extra properties to include
            
        Returns:
            STAC Item
        """
        import uuid
        from shapely.geometry import box, mapping
        
        # Generate ID if not provided
        if item_id is None:
            file_name = Path(metadata.get("file_path", "")).stem
            item_id = f"{file_name}-{uuid.uuid4().hex[:8]}"
        
        # Create geometry from bounds
        bounds = metadata.get("bounds")
        if bounds:
            # Convert numpy types to native Python types for JSON serialization
            bounds = [float(b) for b in bounds]
            geom = box(*bounds)
            geometry = mapping(geom)
            bbox = bounds
        else:
            geometry = {"type": "Polygon", "coordinates": [[[-180, -90], [180, -90], [180, 90], [-180, 90], [-180, -90]]]}
            bbox = [-180, -90, 180, 90]
        
        # Build properties
        properties = {
            "title": Path(metadata.get("file_path", "")).name,
            "file_format": metadata.get("file_format"),
            "crs": metadata.get("crs"),
        }
        
        if metadata.get("geometry_type"):
            properties["geometry_type"] = metadata["geometry_type"]
            properties["feature_count"] = metadata.get("feature_count")
        
        if additional_properties:
            properties.update(additional_properties)
        
        # Asset type
        file_format = metadata.get("file_format", "")
        if file_format in ["parquet", "geoparquet"]:
            asset_type = "application/vnd.apache.parquet"
        elif file_format in ["tiff", "geotiff"]:
            asset_type = "image/tiff; application=geotiff; profile=cloud-optimized"
        else:
            asset_type = "application/octet-stream"
        
        # Column schema
        column_schema = None
        if metadata.get("columns"):
            column_schema = [
                {"name": col["name"], "type": col["dtype"]}
                for col in metadata["columns"]
            ]
        
        return self.create_stac_item(
            item_id=item_id,
            geometry=geometry,
            bbox=bbox,
            properties=properties,
            asset_href=asset_href,
            asset_type=asset_type,
            collection_id=collection_id,
            column_schema=column_schema,
        )
    
    def search(
        self,
        bbox: Optional[list[float]] = None,
        datetime_range: Optional[str] = None,
        collections: Optional[list[str]] = None,
        properties: Optional[dict] = None,
        limit: int = 100,
    ) -> list[Item]:
        """
        Search the STAC catalog for matching items.
        
        Args:
            bbox: Bounding box filter [minx, miny, maxx, maxy]
            datetime_range: DateTime range filter (e.g., "2023-01-01/2023-12-31")
            collections: List of collection IDs to search
            properties: Property filters (exact match)
            limit: Maximum number of results
            
        Returns:
            List of matching STAC Items
        """
        from shapely.geometry import box as shapely_box
        
        results = []
        
        # Get collections to search
        if collections:
            search_collections = [
                self.catalog.get_child(c) for c in collections
                if self.catalog.get_child(c) is not None
            ]
        else:
            search_collections = list(self.catalog.get_children())
        
        # Create search bbox if provided
        search_geom = None
        if bbox:
            search_geom = shapely_box(*bbox)
        
        # Search through collections
        for collection in search_collections:
            if not isinstance(collection, Collection):
                continue
            
            for item in collection.get_items():
                # Check bbox intersection
                if search_geom and item.bbox:
                    item_geom = shapely_box(*item.bbox)
                    if not search_geom.intersects(item_geom):
                        continue
                
                # Check datetime range
                if datetime_range and item.datetime:
                    # Simple date range check
                    start, end = datetime_range.split("/")
                    item_date = item.datetime.date()
                    if start and item_date < datetime.fromisoformat(start).date():
                        continue
                    if end and end != ".." and item_date > datetime.fromisoformat(end).date():
                        continue
                
                # Check properties
                if properties:
                    match = True
                    for key, value in properties.items():
                        if item.properties.get(key) != value:
                            match = False
                            break
                    if not match:
                        continue
                
                results.append(item)
                
                if len(results) >= limit:
                    break
            
            if len(results) >= limit:
                break
        
        console.print(f"[blue]Found {len(results)} items[/blue]")
        return results
    
    def get_item(self, item_id: str, collection_id: Optional[str] = None) -> Optional[Item]:
        """
        Get a specific item by ID.
        
        Args:
            item_id: Item ID to find
            collection_id: Collection to search in (searches all if None)
            
        Returns:
            STAC Item or None if not found
        """
        if collection_id:
            collection = self.catalog.get_child(collection_id)
            if collection:
                return collection.get_item(item_id)
        else:
            for collection in self.catalog.get_children():
                if isinstance(collection, Collection):
                    item = collection.get_item(item_id)
                    if item:
                        return item
        
        return None
    
    def get_item_schema(self, item_id: str) -> Optional[list[dict]]:
        """
        Get the column schema for an item.
        
        Args:
            item_id: Item ID
            
        Returns:
            List of column definitions or None
        """
        item = self.get_item(item_id)
        if item:
            return item.properties.get("table:columns")
        return None
    
    def list_items(self, collection_id: Optional[str] = None) -> list[dict]:
        """List all items with basic info."""
        items = []
        
        if collection_id:
            collections = [self.catalog.get_child(collection_id)]
        else:
            collections = list(self.catalog.get_children())
        
        for collection in collections:
            if isinstance(collection, Collection):
                for item in collection.get_items():
                    items.append({
                        "id": item.id,
                        "collection": collection.id,
                        "title": item.properties.get("title"),
                        "datetime": str(item.datetime),
                        "bbox": item.bbox,
                    })
        
        return items
