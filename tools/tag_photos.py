"""
Tag the persons in each photo with a small local window (Tkinter).

Run (from the project root):
    .venv\\Scripts\\python tools\\tag_photos.py --source <folder with photos> --out <folder for face_tags.csv>
Test example:
    .venv\\Scripts\\python tools\\tag_photos.py --source tests\\fixtures --out data\\test

What it does:
- Walks --source recursively (same extensions as scan_photos.py).
- One row per unique photo = unique content (SHA-256, the same value as photo_id in the graph).
  Exact duplicates are one row: "beach_2019.jpg (2)" = first file name found + number of copies.
- Click a row: the photo is shown on the right. Type the persons in the field below the table,
  separated by ";" (e.g. "Ana Test; Bruno Test"), press Enter (applies and moves to the next row).
- Save (button or Ctrl+S) writes <out>/face_tags.csv with columns photo_id, file_name, person_names.
  Rows of face_tags.csv for photos that are NOT in --source (tagged from another folder) are kept.
  A photo whose names are cleared is removed from the file.

Name rule: spaces at the start/end are removed and runs of spaces become one space
("  Ana   Test " -> "Ana Test"); the same name twice in one photo (ignoring case) is kept once.

Privacy: everything runs locally. The terminal shows counts only, never paths or names.
"""

import argparse
import csv
import os
import re
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageOps, ImageTk

# Reuse the scanner's file walk and hash, so the photo_id here is exactly the photo_id in the graph.
# Importing scan_photos also registers the HEIC plugin (ADR 0013).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scan_photos import find_images, sha256_of  # noqa: E402

TAGS_FILE = "face_tags.csv"
TAGS_HEADER = ["photo_id", "file_name", "person_names"]
NAME_SEPARATOR = ";"


# ---------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------
def clean_name(name):
    """'  Ana   Test ' -> 'Ana Test'."""
    return re.sub(r"\s+", " ", name).strip()


def parse_names(text):
    """'Ana Test; bruno test;ana test' -> ['Ana Test', 'bruno test'] (duplicates ignoring case dropped)."""
    names, seen = [], set()
    for part in text.split(NAME_SEPARATOR):
        name = clean_name(part)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)
    return names


def format_names(names):
    return "; ".join(names)


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
def collect_photos(source):
    """{photo_id: [absolute paths of its copies]} in walk order (sorted by relative path)."""
    photos = {}
    paths = find_images(source)
    for i, path in enumerate(paths, 1):
        try:
            digest = sha256_of(path)
        except OSError:
            continue  # unreadable file: skipped here; scan_photos.py logs these
        photos.setdefault(digest, []).append(path)
        if i % 500 == 0:
            print(f"  hashed {i} of {len(paths)} files")
    return photos


def read_tags(path):
    """{photo_id: row} from face_tags.csv, in file order. Missing file -> {}."""
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != TAGS_HEADER:
            raise ValueError(f"{TAGS_FILE} has unexpected columns; expected {','.join(TAGS_HEADER)}")
        return {row["photo_id"]: row for row in reader if row["photo_id"]}


def write_tags(path, rows):
    """Write to a temporary file first, then replace, so a crash never leaves a half-written file."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=TAGS_HEADER)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Window
# ---------------------------------------------------------------------------
class TagApp:
    def __init__(self, root, source, out, photos, tags):
        self.root = root
        self.source = source
        self.tags_path = out / TAGS_FILE
        self.photos = photos              # photo_id -> [paths]
        self.tags = tags                  # photo_id -> row (all rows of face_tags.csv)
        self.names = {pid: parse_names(tags[pid]["person_names"]) if pid in tags else []
                      for pid in photos}  # photo_id -> [names] for the photos in --source
        self.dirty = False
        self.current = None               # photo_id shown on the right
        self.pil_image = None
        self.tk_image = None

        root.title("Tag persons in photos")
        root.geometry("1200x750")
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.bind("<Control-s>", lambda e: self.save())

        # Top: the full source path, always visible.
        top = ttk.Frame(root, padding=(8, 6))
        top.pack(side="top", fill="x")
        ttk.Label(top, text="Source:", font=("", 9, "bold")).pack(side="left")
        ttk.Label(top, text=str(source)).pack(side="left", padx=(4, 0))

        # Bottom: status line.
        self.status = tk.StringVar()
        ttk.Label(root, textvariable=self.status, padding=(8, 4), relief="sunken").pack(side="bottom", fill="x")

        panes = ttk.PanedWindow(root, orient="horizontal")
        panes.pack(fill="both", expand=True)

        # Left: table + entry + save.
        left = ttk.Frame(panes, padding=6)
        panes.add(left, weight=1)
        self.table = ttk.Treeview(left, columns=("photo", "persons"), show="headings", selectmode="browse")
        self.table.heading("photo", text="Photo")
        self.table.heading("persons", text="Persons")
        self.table.column("photo", width=220)
        self.table.column("persons", width=260)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)

        entry_row = ttk.Frame(left)
        ttk.Label(entry_row, text="Persons (separate with ;):").pack(side="left")
        self.entry = ttk.Entry(entry_row)
        self.entry.pack(side="left", fill="x", expand=True, padx=4)
        self.entry.bind("<Return>", self.on_enter)
        ttk.Button(entry_row, text="Save", command=self.save).pack(side="left")

        entry_row.pack(side="bottom", fill="x", pady=(6, 0))
        scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)

        # Right: photo + its full path(s).
        right = ttk.Frame(panes, padding=6)
        panes.add(right, weight=2)
        self.file_label = ttk.Label(right, text="", wraplength=700, justify="left")
        self.file_label.pack(side="bottom", fill="x", pady=(6, 0))
        self.image_label = ttk.Label(right, anchor="center")
        self.image_label.pack(fill="both", expand=True)
        self.image_label.bind("<Configure>", lambda e: self.render_image())

        for pid, paths in sorted(photos.items(), key=lambda item: item[1][0].name.casefold()):
            self.table.insert("", "end", iid=pid, values=(self.display_name(pid), format_names(self.names[pid])))
        self.table.bind("<<TreeviewSelect>>", self.on_select)

        self.update_status()
        first = self.table.get_children()
        if first:
            self.table.selection_set(first[0])
            self.table.focus(first[0])

    def display_name(self, pid):
        paths = self.photos[pid]
        name = paths[0].name
        return f"{name} ({len(paths)})" if len(paths) > 1 else name

    # --- events -----------------------------------------------------------
    def on_select(self, _event=None):
        selected = self.table.selection()
        if not selected or selected[0] == self.current:
            return
        self.apply_entry()  # keep what was typed for the previous photo
        self.current = selected[0]
        self.entry.delete(0, "end")
        self.entry.insert(0, format_names(self.names[self.current]))
        self.entry.focus_set()
        self.show_photo()

    def on_enter(self, _event=None):
        self.apply_entry()
        nxt = self.table.next(self.current) if self.current else ""
        if nxt:
            self.table.selection_set(nxt)
            self.table.focus(nxt)
            self.table.see(nxt)

    def apply_entry(self):
        if self.current is None:
            return
        names = parse_names(self.entry.get())
        if names != self.names[self.current]:
            self.names[self.current] = names
            self.dirty = True
        self.table.set(self.current, "persons", format_names(names))
        self.update_status()

    def on_close(self):
        self.apply_entry()
        if self.dirty:
            answer = messagebox.askyesnocancel("Unsaved changes", "Save changes before closing?")
            if answer is None:
                return
            if answer and not self.save():
                return
        self.root.destroy()

    # --- photo --------------------------------------------------------------
    def show_photo(self):
        paths = self.photos[self.current]
        self.file_label.config(text="\n".join(str(p) for p in paths))
        try:
            with Image.open(paths[0]) as img:
                self.pil_image = ImageOps.exif_transpose(img)  # rotate as the camera intended
                self.pil_image.load()
        except Exception as e:  # corrupt or unsupported file
            self.pil_image = None
            self.image_label.config(image="", text=f"Cannot display this image ({type(e).__name__})")
            return
        self.render_image()

    def render_image(self):
        if self.pil_image is None:
            return
        w, h = self.image_label.winfo_width(), self.image_label.winfo_height()
        if w < 10 or h < 10:
            return
        img = self.pil_image.copy()
        img.thumbnail((w, h))
        self.tk_image = ImageTk.PhotoImage(img)  # keep a reference, or Tkinter shows nothing
        self.image_label.config(image=self.tk_image, text="")

    # --- save ---------------------------------------------------------------
    def save(self):
        self.apply_entry()
        rows = {pid: row for pid, row in self.tags.items() if pid not in self.photos}  # other folders
        for pid in self.photos:
            if self.names[pid]:
                rows[pid] = {"photo_id": pid, "file_name": self.photos[pid][0].name,
                             "person_names": format_names(self.names[pid])}
        # Keep the existing file order; new photos go at the end.
        ordered = [rows[pid] for pid in self.tags if pid in rows]
        ordered += [row for pid, row in rows.items() if pid not in self.tags]
        try:
            write_tags(self.tags_path, ordered)
        except OSError as e:
            messagebox.showerror("Save failed", f"Could not write {TAGS_FILE} ({type(e).__name__}).")
            return False
        self.tags = {row["photo_id"]: row for row in ordered}
        self.dirty = False
        self.update_status(saved=True)
        return True

    def update_status(self, saved=False):
        tagged = sum(1 for names in self.names.values() if names)
        state = "saved" if saved else ("unsaved changes" if self.dirty else "no changes")
        self.status.set(f"{len(self.photos)} photos, {tagged} tagged  |  {self.tags_path}  |  {state}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def parse_args(argv):
    p = argparse.ArgumentParser(description="Tag the persons in each photo (writes face_tags.csv).")
    p.add_argument("--source", required=True, help="folder with the photos (searched recursively)")
    p.add_argument("--out", required=True, help="folder for face_tags.csv (e.g. data\\test)")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    source = Path(args.source).resolve()
    out = Path(args.out)
    if not source.is_dir():
        print("ERROR: --source is not a folder.", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    try:
        tags = read_tags(out / TAGS_FILE)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    print("Hashing files...")
    photos = collect_photos(source)
    print(f"{len(photos)} unique photos; {len(tags)} tagged photos in {TAGS_FILE}.")

    root = tk.Tk()
    TagApp(root, source, out, photos, tags)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
