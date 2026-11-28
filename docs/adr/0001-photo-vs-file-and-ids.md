# 0001 — Photo vs File, and how IDs are built

- **Status:** Accepted (2026-11-28). The `file_id` formula may be refined by [0006](0006-file-id-from-storage-and-relative-path.md).

## Context
The same picture often exists as several copies (backups, exports, phone + laptop).
The graph must show "one picture, many copies" and make duplicates easy to find.

## Decision
- **Photo** = the logical image. **File** = one physical copy at one location.
  Duplicates are several `File` nodes connected `FILE_OF` to one `Photo`.
- `photo_id` = SHA-256 of the file **content**. Byte-identical copies collapse into one Photo.
- `file_id` = hash of the file's **full path**.
- `File.sha256` is also stored on each File (non-unique index), so files can be searched by hash.

## Consequences
- Exact duplicates are detected for free (same content hash).
- A **re-saved** copy (same picture, re-encoded, different bytes) becomes a **separate** Photo.
  Detecting visually-identical pictures would need perceptual hashing (not in scope yet).
- Editing a photo (even only its EXIF) changes its bytes and therefore its `photo_id`.
- Hashing reads every file completely; a first scan of a large library takes time.
