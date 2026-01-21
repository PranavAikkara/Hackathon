"""
Layer 1: Data Foundation - Reception Module

Handles multi-format geospatial file uploads and storage operations.
Supports: .shp, .geojson, .tiff, .kml, .csv, .gpkg

Supports both local filesystem and Azure Blob Storage.
"""

import os
import tempfile
import zipfile
from enum import Enum
from pathlib import Path
from typing import BinaryIO, Optional

from rich.console import Console

from config import get_settings

console = Console()


class FileFormat(Enum):
    """Supported geospatial file formats."""
    SHAPEFILE = "shp"
    GEOJSON = "geojson"
    GEOTIFF = "tiff"
    KML = "kml"
    CSV = "csv"
    GEOPACKAGE = "gpkg"
    PARQUET = "parquet"
    UNKNOWN = "unknown"


def detect_file_format(file_path: str | Path) -> FileFormat:
    """
    Detect the geospatial file format from file extension.
    
    Args:
        file_path: Path to the file
        
    Returns:
        FileFormat enum value
    """
    ext = Path(file_path).suffix.lower().lstrip(".")
    
    format_map = {
        "shp": FileFormat.SHAPEFILE,
        "geojson": FileFormat.GEOJSON,
        "json": FileFormat.GEOJSON,
        "tiff": FileFormat.GEOTIFF,
        "tif": FileFormat.GEOTIFF,
        "kml": FileFormat.KML,
        "csv": FileFormat.CSV,
        "gpkg": FileFormat.GEOPACKAGE,
        "parquet": FileFormat.PARQUET,
        "geoparquet": FileFormat.PARQUET,
    }
    
    return format_map.get(ext, FileFormat.UNKNOWN)


def is_vector_format(file_format: FileFormat) -> bool:
    """Check if the format is a vector format."""
    return file_format in {
        FileFormat.SHAPEFILE,
        FileFormat.GEOJSON,
        FileFormat.KML,
        FileFormat.CSV,
        FileFormat.GEOPACKAGE,
        FileFormat.PARQUET,
    }


def is_raster_format(file_format: FileFormat) -> bool:
    """Check if the format is a raster format."""
    return file_format == FileFormat.GEOTIFF


class LocalStorage:
    """
    Local filesystem storage for development mode.
    
    Mirrors the AzureBlobStorage interface for seamless switching.
    """
    
    def __init__(self):
        settings = get_settings()
        self.data_dir = Path(settings.local.data_dir)
        self.output_dir = Path(settings.local.output_dir)
        
        # Ensure directories exist
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def upload_file(
        self,
        file_path: str | Path,
        blob_name: Optional[str] = None,
        container: str = "staging",
        overwrite: bool = True,
    ) -> str:
        """Copy file to local storage (simulates upload)."""
        import shutil
        
        file_path = Path(file_path)
        blob_name = blob_name or file_path.name
        
        target_dir = self.data_dir / container
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / blob_name
        
        if target_path != file_path:
            shutil.copy2(file_path, target_path)
        
        console.print(f"[green]Saved: {blob_name} to {container}[/green]")
        return str(target_path.absolute())
    
    def download_file(
        self,
        blob_name: str,
        local_path: str | Path,
        container: str = "staging",
    ) -> Path:
        """Copy file from local storage."""
        import shutil
        
        source = self.data_dir / container / blob_name
        local_path = Path(local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        
        shutil.copy2(source, local_path)
        return local_path
    
    def list_blobs(self, container: str = "staging", prefix: str = "") -> list[str]:
        """List files in local storage."""
        container_dir = self.data_dir / container
        if not container_dir.exists():
            return []
        
        files = []
        for f in container_dir.iterdir():
            if f.is_file() and f.name.startswith(prefix):
                files.append(f.name)
        return files
    
    def get_blob_url(self, blob_name: str, container: str = "production") -> str:
        """Get the local path as URL."""
        return str((self.data_dir / container / blob_name).absolute())


class AzureBlobStorage:
    """
    Azure Blob Storage client for the OmniSpatial Data Lakehouse.
    
    Handles upload/download of raw and processed geospatial files.
    """
    
    def __init__(self):
        # Lazy import to avoid issues when Azure SDK not needed
        from azure.storage.blob import BlobServiceClient, ContainerClient
        
        settings = get_settings()
        self.settings = settings.azure
        
        # Initialize blob service client
        self._blob_service_client = BlobServiceClient.from_connection_string(
            self.settings.connection_string
        )
        self._ContainerClient = ContainerClient
        
    def _get_container_client(self, container_name: str):
        """Get or create a container client."""
        container_client = self._blob_service_client.get_container_client(container_name)
        
        # Create container if it doesn't exist
        if not container_client.exists():
            container_client.create_container()
            console.print(f"[green]Created container: {container_name}[/green]")
            
        return container_client
    
    @property
    def staging_container(self):
        """Get the staging container client."""
        return self._get_container_client(self.settings.staging_container)
    
    @property
    def production_container(self):
        """Get the production container client."""
        return self._get_container_client(self.settings.production_container)
    
    def upload_file(
        self,
        file_path: str | Path,
        blob_name: Optional[str] = None,
        container: str = "staging",
        overwrite: bool = True,
    ) -> str:
        """Upload a file to Azure Blob Storage."""
        file_path = Path(file_path)
        blob_name = blob_name or file_path.name
        
        container_client = (
            self.staging_container if container == "staging" 
            else self.production_container
        )
        
        blob_client = container_client.get_blob_client(blob_name)
        
        with open(file_path, "rb") as data:
            blob_client.upload_blob(data, overwrite=overwrite)
            
        console.print(f"[green]Uploaded: {blob_name} to {container}[/green]")
        return blob_client.url
    
    def upload_stream(
        self,
        data: BinaryIO,
        blob_name: str,
        container: str = "staging",
        overwrite: bool = True,
    ) -> str:
        """Upload a file stream to Azure Blob Storage."""
        container_client = (
            self.staging_container if container == "staging" 
            else self.production_container
        )
        
        blob_client = container_client.get_blob_client(blob_name)
        blob_client.upload_blob(data, overwrite=overwrite)
        
        return blob_client.url
    
    def download_file(
        self,
        blob_name: str,
        local_path: str | Path,
        container: str = "staging",
    ) -> Path:
        """Download a blob to a local file."""
        local_path = Path(local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        
        container_client = (
            self.staging_container if container == "staging" 
            else self.production_container
        )
        
        blob_client = container_client.get_blob_client(blob_name)
        
        with open(local_path, "wb") as file:
            download_stream = blob_client.download_blob()
            file.write(download_stream.readall())
            
        console.print(f"[green]Downloaded: {blob_name} to {local_path}[/green]")
        return local_path
    
    def list_blobs(self, container: str = "staging", prefix: str = "") -> list[str]:
        """List all blobs in a container with optional prefix filter."""
        container_client = (
            self.staging_container if container == "staging" 
            else self.production_container
        )
        
        return [blob.name for blob in container_client.list_blobs(name_starts_with=prefix)]
    
    def get_blob_url(self, blob_name: str, container: str = "production") -> str:
        """Get the URL for a blob."""
        container_client = (
            self.staging_container if container == "staging" 
            else self.production_container
        )
        return container_client.get_blob_client(blob_name).url


def get_storage():
    """
    Get the appropriate storage backend based on settings.
    
    Returns LocalStorage in local mode, AzureBlobStorage otherwise.
    """
    settings = get_settings()
    if settings.local.mode:
        return LocalStorage()
    else:
        return AzureBlobStorage()


def receive_file(
    file_path: str | Path,
    upload_to_staging: bool = True,
) -> dict:
    """
    Receive and process an incoming geospatial file.
    
    This is the entry point for the Ingestion Vortex.
    
    Args:
        file_path: Path to the input file
        upload_to_staging: Whether to upload to staging (Azure or local)
        
    Returns:
        Dictionary with file metadata and status
    """
    file_path = Path(file_path)
    
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    
    # Detect file format
    file_format = detect_file_format(file_path)
    
    if file_format == FileFormat.UNKNOWN:
        raise ValueError(f"Unsupported file format: {file_path.suffix}")
    
    result = {
        "file_name": file_path.name,
        "file_path": str(file_path),
        "file_format": file_format.value,
        "is_vector": is_vector_format(file_format),
        "is_raster": is_raster_format(file_format),
        "file_size_bytes": file_path.stat().st_size,
    }
    
    # Upload to staging if requested
    if upload_to_staging:
        storage = get_storage()
        
        # For shapefiles, we need to upload all associated files
        if file_format == FileFormat.SHAPEFILE:
            # Create a zip of all shapefile components
            shp_dir = file_path.parent
            shp_name = file_path.stem
            
            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
                with zipfile.ZipFile(tmp, "w") as zf:
                    for ext in [".shp", ".shx", ".dbf", ".prj", ".cpg", ".sbn", ".sbx"]:
                        component = shp_dir / f"{shp_name}{ext}"
                        if component.exists():
                            zf.write(component, component.name)
                
                tmp_path = tmp.name
            
            blob_url = storage.upload_file(tmp_path, f"{shp_name}.zip")
            os.unlink(tmp_path)
        else:
            blob_url = storage.upload_file(file_path)
        
        result["staging_url"] = blob_url
        result["status"] = "staged"
    else:
        result["status"] = "received"
    
    console.print(f"[bold green]✓ File received:[/bold green] {file_path.name}")
    console.print(f"  Format: {file_format.value}")
    console.print(f"  Type: {'Vector' if result['is_vector'] else 'Raster'}")
    
    return result
