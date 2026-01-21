# OmniSpatial: Unified Spatial Reasoning Engine

Cloud-native platform that replaces legacy GIS silos with a **Spatial Data Lakehouse** featuring deterministic AI-powered spatial intelligence.

## 🏗️ Architecture

OmniSpatial uses a **4-layer architecture**:

```
┌─────────────────────────────────────────────────────────────┐
│  Layer 4: Interface & Action                                │
│  FastAPI REST API • Azure Functions • Mapbox Frontend       │
├─────────────────────────────────────────────────────────────┤
│  Layer 3: Intelligent Reasoning                             │
│  LangGraph Agent • DuckDB Spatial • SQLGlot Validation      │
├─────────────────────────────────────────────────────────────┤
│  Layer 2: Context & Discovery                               │
│  STAC Catalog • Neo4j Knowledge Graph                       │
├─────────────────────────────────────────────────────────────┤
│  Layer 1: Data Foundation                                   │
│  Azure Blob Storage • GeoParquet • Cloud Optimized GeoTIFF  │
└─────────────────────────────────────────────────────────────┘
```

## 🚀 Quick Start

### Prerequisites

- Python 3.10+
- Azure Account (or Azurite for local development)
- Neo4j (optional, for Knowledge Graph)

### Installation

```bash
cd omnispatial

# Create virtual environment
python -m venv venv
venv\Scripts\activate  # Windows
# source venv/bin/activate  # Linux/Mac

# Install dependencies
pip install -e .

# Copy environment template
copy .env.example .env
# Edit .env with your configuration
```

### Local Development

```bash
# Set up for local development (uses Azurite)
set AZURE_USE_AZURITE=true

# Start Azurite (Azure Storage Emulator)
azurite --silent --location ./azurite-data

# Run Layer 1 - Ingest a file
python -m layer1_data.main --test --skip-upload

# Run Layer 2 - Initialize STAC catalog
python -m layer2_discovery.main create-catalog

# Run Layer 3 - Test DuckDB
python -m layer3_reasoning.main test-duckdb

# Run Layer 4 - Start API server
python -m layer4_interface.main serve
```

## 📁 Project Structure

```
omnispatial/
├── config/                     # Configuration settings
│   └── settings.py             # Pydantic Settings for all layers
├── layer1_data/                # Data Foundation
│   ├── main.py                 # CLI entrypoint
│   ├── reception.py            # File upload & Azure Blob Storage
│   ├── inspection.py           # GDAL/Fiona metadata extraction
│   ├── semantic_mapping.py     # LLM column canonicalization
│   ├── transformation.py       # GeoParquet/COG conversion
│   └── indexing.py             # Hilbert/S2 spatial indexing
├── layer2_discovery/           # Context & Discovery
│   ├── main.py                 # CLI entrypoint
│   ├── stac_catalog.py         # STAC catalog management
│   └── knowledge_graph.py      # Neo4j Knowledge Graph
├── layer3_reasoning/           # Intelligent Reasoning
│   ├── main.py                 # CLI entrypoint
│   ├── agent.py                # LangGraph agent
│   ├── duckdb_engine.py        # DuckDB Spatial queries
│   ├── sql_validator.py        # SQLGlot validation
│   └── tools/                  # LangChain tools
├── layer4_interface/           # Interface & Action
│   ├── main.py                 # CLI entrypoint
│   ├── api.py                  # FastAPI application
│   └── schemas.py              # Pydantic models
├── infra/                      # Azure Bicep IaC
│   ├── main.bicep              # Main deployment
│   ├── storage.bicep           # Storage Account
│   ├── functions.bicep         # Function App
│   └── parameters.json         # Deployment parameters
└── pyproject.toml              # Project dependencies
```

## 🔧 Configuration

Set these environment variables in `.env`:

```bash
# Azure Blob Storage
AZURE_STORAGE_CONNECTION_STRING=your_connection_string
AZURE_USE_AZURITE=true  # For local development

# LLM (via litellm)
LLM_MODEL=gemini/gemini-2.0-flash
GEMINI_API_KEY=your_api_key

# Neo4j (optional)
NEO4J_URI=bolt://localhost:7687
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=password
```

## 🛠️ Layer Commands

### Layer 1: Data Foundation

```bash
# Ingest a file
python -m layer1_data.main ingest --file path/to/data.shp

# Inspect a file
python -m layer1_data.main inspect path/to/data.geojson

# Test with sample data
python -m layer1_data.main ingest --test --skip-upload
```

### Layer 2: Context & Discovery

```bash
# Initialize STAC catalog
python -m layer2_discovery.main create-catalog

# Search catalog
python -m layer2_discovery.main search --bbox "80,12,81,13"

# Setup Knowledge Graph
python -m layer2_discovery.main setup-kg
python -m layer2_discovery.main seed-kg
```

### Layer 3: Intelligent Reasoning

```bash
# Natural language query
python -m layer3_reasoning.main query "Show agricultural land in Chennai"

# Interactive chat
python -m layer3_reasoning.main chat

# Validate SQL
python -m layer3_reasoning.main validate "SELECT * FROM read_parquet('data.parquet')"

# Execute SQL
python -m layer3_reasoning.main execute "SELECT * FROM ..." --output results.json
```

### Layer 4: Interface

```bash
# Start API server
python -m layer4_interface.main serve --port 8000

# API docs available at http://localhost:8000/docs
```

## 🌐 API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Health check |
| `/stats` | GET | System statistics |
| `/ingest` | POST | Upload and ingest file |
| `/search` | POST | Search STAC catalog |
| `/datasets/{id}` | GET | Get dataset details |
| `/query` | POST | Natural language query |
| `/sql` | POST | Execute/validate SQL |

## ☁️ Azure Deployment

```bash
# Login to Azure
az login

# Create resource group
az group create --name omnispatial-rg --location eastus

# Deploy infrastructure
az deployment group create \
  --resource-group omnispatial-rg \
  --template-file infra/main.bicep \
  --parameters infra/parameters.json
```

## 📊 Key Features

- **Zero Hallucinations**: STAC + SQLGlot validation ensures queries use exact schema
- **10x Faster Queries**: Hilbert-indexed GeoParquet with columnar pruning
- **80% Less Data Transfer**: Only fetch needed columns and rows
- **Serverless**: DuckDB in-process + Azure Functions
- **Cloud-Native**: GeoParquet + COG on Azure Blob Storage

## 📚 Documentation

- [STAC.md](../STAC.md) - Understanding STAC in OmniSpatial
- [OmniSpatial HLD.md](../OmniSpatial%20HLD.md) - High Level Design

## 📝 License

MIT
