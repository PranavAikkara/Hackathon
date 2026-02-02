"""
OmniSpatial Configuration Settings

Centralized configuration for all layers using Pydantic Settings.
Loads from environment variables and .env file.
"""

from functools import lru_cache
from typing import Optional, Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LocalSettings(BaseSettings):
    """Local development settings."""
    
    model_config = SettingsConfigDict(env_prefix="LOCAL_")
    
    # Enable local mode (skip Azure, use local filesystem)
    mode: bool = Field(default=True, description="Use local filesystem instead of Azure")
    
    # Local data directories
    data_dir: str = Field(default="./data")
    output_dir: str = Field(default="./data/output")
    stac_dir: str = Field(default="./data/stac_catalog")
    
    # Spatial Engine Selection: "duckdb" or "sedonadb"
    spatial_engine: Literal["duckdb", "sedonadb"] = Field(
        default="duckdb", 
        validation_alias="SPATIAL_ENGINE"
    )
    



class AzureSettings(BaseSettings):
    """Azure Blob Storage configuration."""
    
    model_config = SettingsConfigDict(env_prefix="AZURE_")
    
    storage_account_name: str = Field(default="omnispatialdev")
    storage_connection_string: Optional[str] = Field(default=None)
    staging_container: str = Field(default="staging")
    production_container: str = Field(default="production")
    
    # For local development with Azurite
    use_azurite: bool = Field(default=False)
    azurite_connection_string: str = Field(
        default="DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;"
        "AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;"
        "BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;"
    )
    
    @property
    def connection_string(self) -> str:
        """Get the appropriate connection string based on environment."""
        if self.use_azurite:
            return self.azurite_connection_string
        if self.storage_connection_string:
            return self.storage_connection_string
        raise ValueError("AZURE_STORAGE_CONNECTION_STRING must be set for production")


class Neo4jSettings(BaseSettings):
    """Neo4j Knowledge Graph configuration."""
    
    model_config = SettingsConfigDict(env_prefix="NEO4J_")
    
    uri: str = Field(default="bolt://localhost:7687")
    username: str = Field(default="neo4j")
    password: str = Field(default="password")
    database: str = Field(default="neo4j")


class LLMSettings(BaseSettings):
    """LLM configuration using litellm."""
    
    model_config = SettingsConfigDict(env_prefix="LLM_")
    
    # Model identifier for litellm (supports 100+ providers)
    # Examples: "gpt-4", "claude-3-opus", "gemini/gemini-1.5-flash", "azure/gpt-4"
    model: str = Field(default="gemini/gemini-2.0-flash")
    
    # API keys (litellm reads from env vars automatically)
    # Set OPENAI_API_KEY, ANTHROPIC_API_KEY, GEMINI_API_KEY, etc.
    api_key: Optional[str] = Field(default=None)
    
    # Model parameters
    temperature: float = Field(default=0.1)
    max_tokens: int = Field(default=4096)


class STACSettings(BaseSettings):
    """STAC Catalog configuration."""
    
    model_config = SettingsConfigDict(env_prefix="STAC_")
    
    catalog_id: str = Field(default="omnispatial-catalog")
    catalog_title: str = Field(default="OmniSpatial Data Catalog")
    catalog_description: str = Field(
        default="Unified spatial data catalog for the OmniSpatial Data Lakehouse"
    )
    # Local path for STAC catalog JSON files (for development)
    local_catalog_path: str = Field(default="./stac_catalog")


class DuckDBSettings(BaseSettings):
    """DuckDB Spatial Engine configuration."""
    
    model_config = SettingsConfigDict(env_prefix="DUCKDB_")
    
    # Database path (":memory:" for in-memory, or path to .duckdb file)
    database_path: str = Field(default=":memory:")
    
    # Extensions to load
    extensions: list[str] = Field(default=["spatial", "azure", "parquet"])


class Settings(BaseSettings):
    """Main application settings aggregating all subsettings."""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )
    
    # Application settings
    app_name: str = Field(default="OmniSpatial")
    debug: bool = Field(default=False)
    log_level: str = Field(default="INFO")
    
    # Subsettings
    local: LocalSettings = Field(default_factory=LocalSettings)
    azure: AzureSettings = Field(default_factory=AzureSettings)
    neo4j: Neo4jSettings = Field(default_factory=Neo4jSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    stac: STACSettings = Field(default_factory=STACSettings)
    duckdb: DuckDBSettings = Field(default_factory=DuckDBSettings)


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
