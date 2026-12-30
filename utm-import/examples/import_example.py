#!/usr/bin/env python3
"""Import the repo's example pack and print the concrete result.

Host profile: the pack's target class (iOS phone, 4 GB RAM, 6 cores,
no JIT). Guest declares all four virtio drivers. Frontend capabilities
are the conservative defaults (no snapshot resume / iothreads /
hugepages / io_uring), so the pack's snapshot request is downgraded
with a diagnostic instead of being silently honoured.

Run: python3 utm-import/examples/import_example.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "python_mirror"))
from qtp_utm_import import import_pack  # noqa: E402

REPO = os.path.join(os.path.dirname(__file__), "..", "..")
PACK = os.path.join(REPO, "packs", "utm-se-iphone13", "pack.json")


def main():
    with open(PACK, "rb") as fh:
        result = import_pack(
            fh.read(),
            host_ram_mb=4096,
            host_core_count=6,
            platform="ios",
            jit_available=False,
            guest_drivers_available=["virtio_net", "virtio_blk",
                                     "virtio_gpu", "virtio_balloon"],
        )
    print(f"pack: {result['pack_id']} v{result['pack_version']}")
    print(f"title: {result['title']}")
    print(f"evidence: {result['evidence_status']}")
    print()
    print("QEMU arguments:")
    print("  " + " ".join(result["qemu_arguments"]))
    print()
    print("UTM config values:")
    print(json.dumps(result["utm_config"], indent=2, sort_keys=True))
    print()
    print("Thermal profile:")
    print(json.dumps(result["thermal_profile"], indent=2,
                     sort_keys=True))
    print()
    print("Driver declarations (declare-only, never bundled/fetched):")
    print(json.dumps(result["driver_declarations"], indent=2,
                     sort_keys=True))
    print()
    print("Diagnostics:")
    for line in result["diagnostics"]:
        print(f"  - {line}")
    print()
    print("Explanation:")
    for line in result["explanation"]:
        print(f"  - {line}")


if __name__ == "__main__":
    main()
