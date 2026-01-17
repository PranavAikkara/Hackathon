"""
SIDE-BY-SIDE COMPARISON DEMO
============================
Run both legacy and cloud-native approaches on the same data
to demonstrate the performance difference.

Usage:
    python compare_approaches.py --file path/to/dem.tif --bbox "minx,miny,maxx,maxy"
"""

import argparse
import json
from pathlib import Path

# Import both approaches
from legacy_elevation_query import query_elevation_legacy
from cloud_native_elevation_query import query_elevation_cloud_native


def compare_approaches(
    file_path: str,
    bbox: tuple[float, float, float, float],
) -> dict:
    """
    Run both approaches and compare results.
    """
    print("\n" + "="*70)
    print("   OmniSpatial: Legacy vs Cloud-Native Comparison")
    print("="*70)
    
    # Run legacy approach
    print("\n>>> Running LEGACY approach...")
    legacy_result = query_elevation_legacy(file_path, bbox)
    
    # Run cloud-native approach (on same file, assuming it's already a COG)
    print("\n>>> Running CLOUD-NATIVE approach...")
    cloud_result = query_elevation_cloud_native(file_path, bbox, is_remote=False)
    
    # Comparison summary
    print("\n" + "="*70)
    print("   📊 COMPARISON SUMMARY")
    print("="*70)
    
    legacy_time = legacy_result["timing"]["total_s"]
    cloud_time = cloud_result["timing"]["total_s"]
    speedup = legacy_time / cloud_time if cloud_time > 0 else float('inf')
    
    legacy_bytes = legacy_result.get("file_size_mb", 0) * 1024 * 1024
    cloud_bytes = cloud_result.get("bytes_transferred", 0)
    bandwidth_reduction = (1 - cloud_bytes / legacy_bytes) * 100 if legacy_bytes > 0 else 0
    
    print(f"""
    ┌─────────────────────────────────────────────────────────────────┐
    │                        LEGACY          CLOUD-NATIVE             │
    ├─────────────────────────────────────────────────────────────────┤
    │  Total Time:          {legacy_time:>6.3f}s         {cloud_time:>6.3f}s              │
    │  Data Transferred:    {legacy_bytes/1024/1024:>6.2f} MB       {cloud_bytes/1024:>6.2f} KB            │
    │  Min Elevation:       {legacy_result['min_elevation'] or 'N/A':>6}          {cloud_result['min_elevation'] or 'N/A':>6}             │
    │  Max Elevation:       {legacy_result['max_elevation'] or 'N/A':>6}          {cloud_result['max_elevation'] or 'N/A':>6}             │
    ├─────────────────────────────────────────────────────────────────┤
    │  🚀 Speedup:                    {speedup:>5.1f}x faster                   │
    │  💰 Bandwidth Reduction:        {bandwidth_reduction:>5.1f}%                        │
    └─────────────────────────────────────────────────────────────────┘
    """)
    
    return {
        "legacy": legacy_result,
        "cloud_native": cloud_result,
        "comparison": {
            "speedup_factor": speedup,
            "bandwidth_reduction_percent": bandwidth_reduction,
        }
    }


def main():
    parser = argparse.ArgumentParser(
        description="Compare Legacy vs Cloud-Native Elevation Query"
    )
    parser.add_argument(
        "--file", "-f",
        required=True,
        help="Path to COG file (for fair comparison, use a COG)"
    )
    parser.add_argument(
        "--bbox", "-b",
        required=True,
        help="Bounding box as 'minx,miny,maxx,maxy' in WGS84"
    )
    parser.add_argument(
        "--output", "-o",
        help="Optional: Save results to JSON file"
    )
    
    args = parser.parse_args()
    
    # Parse bbox
    bbox = tuple(map(float, args.bbox.split(",")))
    if len(bbox) != 4:
        print("Error: bbox must have 4 values: minx,miny,maxx,maxy")
        return
    
    result = compare_approaches(args.file, bbox)
    
    if args.output:
        with open(args.output, "w") as f:
            json.dump(result, f, indent=2, default=str)
        print(f"\nResults saved to: {args.output}")
    
    return result


if __name__ == "__main__":
    main()
