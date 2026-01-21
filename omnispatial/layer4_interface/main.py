"""
Layer 4: Interface & Action - Local Entrypoint

Run the FastAPI server locally for testing.

Usage:
    python -m layer4_interface.main
    python -m layer4_interface.main --port 8080
"""

import sys
from pathlib import Path
from typing import Optional

import typer
import uvicorn
from rich.console import Console

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

app = typer.Typer(help="Layer 4: Interface & Action")
console = Console()


@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", "--host", "-h", help="Host to bind to"),
    port: int = typer.Option(8000, "--port", "-p", help="Port to bind to"),
    reload: bool = typer.Option(True, "--reload/--no-reload", help="Enable auto-reload"),
):
    """
    Start the FastAPI server.
    """
    console.print(f"\n[bold blue]OmniSpatial API Server[/bold blue]")
    console.print(f"  URL: http://{host}:{port}")
    console.print(f"  Docs: http://{host}:{port}/docs")
    console.print(f"  ReDoc: http://{host}:{port}/redoc")
    console.print("\n[yellow]Press Ctrl+C to stop[/yellow]\n")
    
    uvicorn.run(
        "layer4_interface.api:app",
        host=host,
        port=port,
        reload=reload,
    )


@app.command()
def test_api():
    """
    Test the API endpoints.
    """
    import requests
    
    base_url = "http://localhost:8000"
    
    tests = [
        ("Health check", "GET", "/health"),
        ("Stats", "GET", "/stats"),
        ("Search (empty)", "POST", "/search", {"limit": 5}),
    ]
    
    console.print("[bold]API Tests:[/bold]\n")
    
    for name, method, endpoint, *data in tests:
        try:
            url = f"{base_url}{endpoint}"
            if method == "GET":
                response = requests.get(url)
            else:
                response = requests.post(url, json=data[0] if data else {})
            
            status = "[green]✓[/green]" if response.status_code == 200 else f"[red]✗ {response.status_code}[/red]"
            console.print(f"{status} {name}: {endpoint}")
            
        except Exception as e:
            console.print(f"[red]✗[/red] {name}: {e}")


def main():
    """Main entry point."""
    app()


if __name__ == "__main__":
    main()
