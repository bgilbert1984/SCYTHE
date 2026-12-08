#!/usr/bin/env python3
"""Attach local GeoIP enrichment to the host nodes of a hypergraph snapshot.

Offline: uses assets/GeoLite2-*.mmdb through ip_enrichment.enrich_graph_node (no network).
Every estimate is INFERRED GeoIP, never a device location. Private, multicast and
unspecified addresses get no geo. Input is not modified.

    python scripts/enrich_snapshot_geo.py SNAPSHOT.json OUT.json
"""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ip_enrichment import enrich_graph_node  # noqa: E402


def enrich_snapshot(snapshot):
    nodes = [enrich_graph_node(n) for n in snapshot.get("nodes", [])]
    out = {**snapshot, "nodes": nodes}
    geo = [n for n in nodes if (n.get("enrichment") or {}).get("geo", {}).get("city")]
    stats = {
        "nodes": len(nodes),
        "with_geo": len([n for n in nodes if (n.get("enrichment") or {}).get("geo")]),
        "with_city": len(geo),
        "top_cities": Counter(
            "%s, %s" % (n["enrichment"]["geo"]["city"], n["enrichment"]["geo"].get("country", ""))
            for n in geo).most_common(5),
    }
    return out, stats


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[0]) as f:
        snapshot = json.load(f)
    out, stats = enrich_snapshot(snapshot)
    with open(argv[1], "w") as f:
        json.dump(out, f)
    print(json.dumps(stats))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
