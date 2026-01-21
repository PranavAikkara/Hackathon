"""
Layer 2: Context & Discovery - Knowledge Graph Module

Manages Neo4j Knowledge Graph for spatial entity relationships.
Maps datasets to regions, policies, and business rules.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Generator, Optional

from neo4j import GraphDatabase, Driver, ManagedTransaction
from rich.console import Console

from config import get_settings

console = Console()


@dataclass
class DatasetNode:
    """Represents a dataset node in the Knowledge Graph."""
    id: str
    name: str
    stac_id: str
    asset_href: str
    file_format: str
    bbox: Optional[list[float]] = None
    properties: Optional[dict] = None


@dataclass
class RegionNode:
    """Represents a geographic region node."""
    id: str
    name: str
    type: str  # state, district, village, etc.
    parent_id: Optional[str] = None
    bbox: Optional[list[float]] = None


@dataclass
class PolicyNode:
    """Represents a policy/regulation node."""
    id: str
    name: str
    type: str  # land_use, environmental, administrative
    description: Optional[str] = None
    applies_to: Optional[list[str]] = None


class KnowledgeGraphManager:
    """
    Manages the Neo4j Knowledge Graph.
    
    Provides methods to create nodes and relationships for:
    - Datasets (STAC items)
    - Geographic regions (administrative hierarchy)
    - Policies and business rules
    
    Example relationships:
    - (Dataset)-[:COVERS]->(Region)
    - (Region)-[:PART_OF]->(Region)
    - (Region)-[:GOVERNED_BY]->(Policy)
    - (Dataset)-[:SUBJECT_TO]->(Policy)
    """
    
    def __init__(self):
        """Initialize the Knowledge Graph Manager."""
        settings = get_settings()
        self._uri = settings.neo4j.uri
        self._username = settings.neo4j.username
        self._password = settings.neo4j.password
        self._database = settings.neo4j.database
        self._driver: Optional[Driver] = None
    
    @property
    def driver(self) -> Driver:
        """Get the Neo4j driver (lazy initialization)."""
        if self._driver is None:
            self._driver = GraphDatabase.driver(
                self._uri,
                auth=(self._username, self._password),
            )
            console.print(f"[green]Connected to Neo4j:[/green] {self._uri}")
        return self._driver
    
    def close(self):
        """Close the Neo4j driver."""
        if self._driver:
            self._driver.close()
            self._driver = None
    
    @contextmanager
    def session(self) -> Generator:
        """Context manager for Neo4j sessions."""
        session = self.driver.session(database=self._database)
        try:
            yield session
        finally:
            session.close()
    
    def verify_connection(self) -> bool:
        """Verify the Neo4j connection is working."""
        try:
            with self.session() as session:
                result = session.run("RETURN 1 AS test")
                record = result.single()
                return record["test"] == 1
        except Exception as e:
            console.print(f"[red]Neo4j connection failed: {e}[/red]")
            return False
    
    def setup_schema(self):
        """Create indexes and constraints for the Knowledge Graph."""
        with self.session() as session:
            # Constraints for unique IDs
            constraints = [
                "CREATE CONSTRAINT dataset_id IF NOT EXISTS FOR (d:Dataset) REQUIRE d.id IS UNIQUE",
                "CREATE CONSTRAINT region_id IF NOT EXISTS FOR (r:Region) REQUIRE r.id IS UNIQUE",
                "CREATE CONSTRAINT policy_id IF NOT EXISTS FOR (p:Policy) REQUIRE p.id IS UNIQUE",
            ]
            
            # Indexes for common queries
            indexes = [
                "CREATE INDEX dataset_stac IF NOT EXISTS FOR (d:Dataset) ON (d.stac_id)",
                "CREATE INDEX region_name IF NOT EXISTS FOR (r:Region) ON (r.name)",
                "CREATE INDEX region_type IF NOT EXISTS FOR (r:Region) ON (r.type)",
            ]
            
            for query in constraints + indexes:
                try:
                    session.run(query)
                except Exception as e:
                    console.print(f"[yellow]Schema setup note: {e}[/yellow]")
            
            console.print("[green]Knowledge Graph schema initialized[/green]")
    
    # ===== Dataset Operations =====
    
    def create_dataset(self, dataset: DatasetNode) -> dict:
        """
        Create a Dataset node in the Knowledge Graph.
        
        Args:
            dataset: DatasetNode with dataset information
            
        Returns:
            Created node properties
        """
        def _create(tx: ManagedTransaction) -> dict:
            query = """
            MERGE (d:Dataset {id: $id})
            SET d.name = $name,
                d.stac_id = $stac_id,
                d.asset_href = $asset_href,
                d.file_format = $file_format,
                d.bbox = $bbox,
                d.created_at = datetime()
            RETURN d
            """
            result = tx.run(
                query,
                id=dataset.id,
                name=dataset.name,
                stac_id=dataset.stac_id,
                asset_href=dataset.asset_href,
                file_format=dataset.file_format,
                bbox=dataset.bbox,
            )
            record = result.single()
            return dict(record["d"]) if record else {}
        
        with self.session() as session:
            node = session.execute_write(_create)
            console.print(f"[green]Created Dataset node:[/green] {dataset.id}")
            return node
    
    def link_dataset_to_region(self, dataset_id: str, region_id: str) -> bool:
        """
        Create a COVERS relationship between a Dataset and Region.
        
        Args:
            dataset_id: Dataset node ID
            region_id: Region node ID
            
        Returns:
            True if relationship created
        """
        def _link(tx: ManagedTransaction) -> bool:
            query = """
            MATCH (d:Dataset {id: $dataset_id})
            MATCH (r:Region {id: $region_id})
            MERGE (d)-[:COVERS]->(r)
            RETURN d, r
            """
            result = tx.run(query, dataset_id=dataset_id, region_id=region_id)
            return result.single() is not None
        
        with self.session() as session:
            success = session.execute_write(_link)
            if success:
                console.print(f"[green]Linked {dataset_id} → COVERS → {region_id}[/green]")
            return success
    
    # ===== Region Operations =====
    
    def create_region(self, region: RegionNode) -> dict:
        """
        Create a Region node in the Knowledge Graph.
        
        Args:
            region: RegionNode with region information
            
        Returns:
            Created node properties
        """
        def _create(tx: ManagedTransaction) -> dict:
            query = """
            MERGE (r:Region {id: $id})
            SET r.name = $name,
                r.type = $type,
                r.bbox = $bbox
            RETURN r
            """
            result = tx.run(
                query,
                id=region.id,
                name=region.name,
                type=region.type,
                bbox=region.bbox,
            )
            record = result.single()
            return dict(record["r"]) if record else {}
        
        with self.session() as session:
            node = session.execute_write(_create)
            
            # Link to parent if specified
            if region.parent_id:
                self.link_region_hierarchy(region.id, region.parent_id)
            
            console.print(f"[green]Created Region node:[/green] {region.name} ({region.type})")
            return node
    
    def link_region_hierarchy(self, child_id: str, parent_id: str) -> bool:
        """
        Create a PART_OF relationship between regions.
        
        Args:
            child_id: Child region ID
            parent_id: Parent region ID
            
        Returns:
            True if relationship created
        """
        def _link(tx: ManagedTransaction) -> bool:
            query = """
            MATCH (child:Region {id: $child_id})
            MATCH (parent:Region {id: $parent_id})
            MERGE (child)-[:PART_OF]->(parent)
            RETURN child, parent
            """
            result = tx.run(query, child_id=child_id, parent_id=parent_id)
            return result.single() is not None
        
        with self.session() as session:
            return session.execute_write(_link)
    
    # ===== Policy Operations =====
    
    def create_policy(self, policy: PolicyNode) -> dict:
        """
        Create a Policy node in the Knowledge Graph.
        
        Args:
            policy: PolicyNode with policy information
            
        Returns:
            Created node properties
        """
        def _create(tx: ManagedTransaction) -> dict:
            query = """
            MERGE (p:Policy {id: $id})
            SET p.name = $name,
                p.type = $type,
                p.description = $description,
                p.applies_to = $applies_to
            RETURN p
            """
            result = tx.run(
                query,
                id=policy.id,
                name=policy.name,
                type=policy.type,
                description=policy.description,
                applies_to=policy.applies_to,
            )
            record = result.single()
            return dict(record["p"]) if record else {}
        
        with self.session() as session:
            node = session.execute_write(_create)
            console.print(f"[green]Created Policy node:[/green] {policy.name}")
            return node
    
    def link_region_to_policy(self, region_id: str, policy_id: str) -> bool:
        """
        Create a GOVERNED_BY relationship between Region and Policy.
        """
        def _link(tx: ManagedTransaction) -> bool:
            query = """
            MATCH (r:Region {id: $region_id})
            MATCH (p:Policy {id: $policy_id})
            MERGE (r)-[:GOVERNED_BY]->(p)
            RETURN r, p
            """
            result = tx.run(query, region_id=region_id, policy_id=policy_id)
            return result.single() is not None
        
        with self.session() as session:
            return session.execute_write(_link)
    
    # ===== Query Operations =====
    
    def find_datasets_for_region(self, region_name: str) -> list[dict]:
        """
        Find all datasets that cover a specific region.
        
        Args:
            region_name: Name of the region
            
        Returns:
            List of dataset information
        """
        def _query(tx: ManagedTransaction) -> list[dict]:
            query = """
            MATCH (d:Dataset)-[:COVERS]->(r:Region)
            WHERE r.name =~ $region_pattern
            RETURN d.id AS id, d.name AS name, d.stac_id AS stac_id,
                   d.asset_href AS asset_href, d.file_format AS file_format,
                   r.name AS region_name
            """
            result = tx.run(query, region_pattern=f"(?i).*{region_name}.*")
            return [dict(record) for record in result]
        
        with self.session() as session:
            return session.execute_read(_query)
    
    def find_policies_for_region(self, region_id: str) -> list[dict]:
        """
        Find all policies that govern a region (including parent regions).
        
        Args:
            region_id: Region ID
            
        Returns:
            List of policy information
        """
        def _query(tx: ManagedTransaction) -> list[dict]:
            query = """
            MATCH (r:Region {id: $region_id})-[:PART_OF*0..5]->(parent:Region)
            MATCH (parent)-[:GOVERNED_BY]->(p:Policy)
            RETURN DISTINCT p.id AS id, p.name AS name, p.type AS type,
                   p.description AS description, parent.name AS governing_region
            """
            result = tx.run(query, region_id=region_id)
            return [dict(record) for record in result]
        
        with self.session() as session:
            return session.execute_read(_query)
    
    def get_dataset_context(self, stac_id: str) -> dict:
        """
        Get full context for a dataset including regions and policies.
        
        Args:
            stac_id: STAC item ID
            
        Returns:
            Dictionary with dataset, regions, and policies
        """
        def _query(tx: ManagedTransaction) -> dict:
            query = """
            MATCH (d:Dataset {stac_id: $stac_id})
            OPTIONAL MATCH (d)-[:COVERS]->(r:Region)
            OPTIONAL MATCH (r)-[:GOVERNED_BY]->(p:Policy)
            OPTIONAL MATCH (r)-[:PART_OF]->(parent:Region)
            RETURN d AS dataset,
                   collect(DISTINCT r) AS regions,
                   collect(DISTINCT p) AS policies,
                   collect(DISTINCT parent) AS parent_regions
            """
            result = tx.run(query, stac_id=stac_id)
            record = result.single()
            
            if not record:
                return {}
            
            return {
                "dataset": dict(record["dataset"]) if record["dataset"] else None,
                "regions": [dict(r) for r in record["regions"] if r],
                "policies": [dict(p) for p in record["policies"] if p],
                "parent_regions": [dict(pr) for pr in record["parent_regions"] if pr],
            }
        
        with self.session() as session:
            return session.execute_read(_query)
    
    def query_cypher(self, query: str, parameters: Optional[dict] = None) -> list[dict]:
        """
        Execute a custom Cypher query.
        
        Args:
            query: Cypher query string
            parameters: Query parameters
            
        Returns:
            List of result records
        """
        with self.session() as session:
            result = session.run(query, parameters or {})
            return [dict(record) for record in result]
    
    def get_stats(self) -> dict:
        """Get Knowledge Graph statistics."""
        with self.session() as session:
            result = session.run("""
                MATCH (d:Dataset) WITH count(d) as datasets
                MATCH (r:Region) WITH datasets, count(r) as regions
                MATCH (p:Policy) WITH datasets, regions, count(p) as policies
                RETURN datasets, regions, policies
            """)
            record = result.single()
            return dict(record) if record else {"datasets": 0, "regions": 0, "policies": 0}
