# 0004 — A StorageLocation = one scanned source folder

- **Status:** Accepted (2026-11-28). Extended by [0010](0010-storage-location-source-ref.md) (`source_ref` safety check).

## Context
`StorageLocation` nodes describe where Files are kept. Options considered:
(a) the folder passed to one scan (`--source`) is one location, named by the user;
(b) each top-level subfolder is its own location.

## Decision
Option (a). `scan_photos.py` takes `--location-name` (required) and `--location-type` (optional,
e.g. "local disk", "external drive"). `storage_id` is a readable slug of the name
(e.g. "Laptop 2024" → `laptop-2024`), so the same name always gives the same ID.

## Consequences
- Duplicates inside one location (e.g. `backup/beach_2019.jpg`) are still found via the shared `sha256`.
- A second drive = a second scan with another `--location-name`.
- Renaming a location creates a new StorageLocation node; the old one must be cleaned up by hand.
