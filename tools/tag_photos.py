"""
Tag the persons in each photo, and enter their details, in a small local window (Tkinter).

Run (from the project root):
    .venv\\Scripts\\python tools\\tag_photos.py --source <folder with photos> --out <folder for the CSVs>
Test example:
    .venv\\Scripts\\python tools\\tag_photos.py --source tests\\fixtures --out data\\test

Two tabs, one Save (button or Ctrl+S) that writes both files in --out:
- Photos tab -> face_tags.csv (photo_id, file_name, person_names). One row per unique photo
  (SHA-256 = photo_id in the graph); exact duplicates shown as "beach_2019.jpg (2)". Click a row to
  see the photo; type persons separated by ";" and press Enter. ADR 0014.
- Persons tab -> persons.csv (person_id, fullname, first_name, last_name, birth_date). Built live
  from the names in the tags; edit first/last name and birth date; renaming a person renames them
  in every tag. ADR 0015.

Full documentation: tools/tag_photos.md.
Privacy: everything runs locally. The terminal shows counts only, never paths or names.
"""

import argparse
import csv
import os
import re
import sys
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageOps, ImageTk

# Reuse the scanner's file walk and hash, so the photo_id here is exactly the photo_id in the graph.
# Importing scan_photos also registers the HEIC plugin (ADR 0013).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scan_photos import find_images, sha256_of  # noqa: E402

TAGS_FILE = "face_tags.csv"
TAGS_HEADER = ["photo_id", "file_name", "person_names"]
PERSONS_FILE = "persons.csv"
PERSONS_HEADER = ["person_id", "fullname", "first_name", "last_name", "birth_date"]
OLD_PERSONS_HEADER = ["person_id", "first_name", "last_name", "birth_date"]  # header-only file from older scans
NAME_SEPARATOR = ";"


# ---------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------
def clean_name(name):
    """'  Ana   Test ' -> 'Ana Test'."""
    return re.sub(r"\s+", " ", name).strip()


def name_key(name):
    """Key for comparing names: ignores upper/lower case."""
    return clean_name(name).casefold()


def parse_names(text):
    """'Ana Test; bruno test;ana test' -> ['Ana Test', 'bruno test'] (duplicates ignoring case dropped)."""
    names, seen = [], set()
    for part in text.split(NAME_SEPARATOR):
        name = clean_name(part)
        if name and name_key(name) not in seen:
            seen.add(name_key(name))
            names.append(name)
    return names


def format_names(names):
    return "; ".join(names)


def split_fullname(fullname):
    """'Maria del Carmen' -> ('Maria', 'del Carmen'): first word / the rest. Only a pre-fill."""
    first, _, last = fullname.partition(" ")
    return first, last


def birth_date_problem(text):
    """None if text is '' or a valid past date YYYY-MM-DD, else a short explanation."""
    if text == "":
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return "Use the format YYYY-MM-DD (e.g. 1985-03-02), or leave it empty."
    try:
        value = date.fromisoformat(text)
    except ValueError:
        return "This date does not exist."
    if value > date.today():
        return "The birth date is in the future."
    return None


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


def read_persons(path):
    """List of person rows from persons.csv. Missing or old header-only file -> []."""
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        header = reader.fieldnames
    if header == OLD_PERSONS_HEADER and not rows:
        return []  # empty template from an older scan: rewritten with the new header on Save
    if header != PERSONS_HEADER:
        raise ValueError(f"{PERSONS_FILE} has unexpected columns; expected {','.join(PERSONS_HEADER)}")
    ids, keys = set(), set()
    for n, row in enumerate(rows, 2):  # line 1 is the header
        pid, key = row["person_id"], name_key(row["fullname"] or "")
        if not re.fullmatch(r"p\d{4,}", pid or "") or pid in ids:
            raise ValueError(f"{PERSONS_FILE} line {n}: person_id missing, malformed or repeated")
        if not key or key in keys:
            raise ValueError(f"{PERSONS_FILE} line {n}: fullname missing or repeated")
        if birth_date_problem(row["birth_date"] or ""):
            raise ValueError(f"{PERSONS_FILE} line {n}: birth_date is not YYYY-MM-DD")
        ids.add(pid)
        keys.add(key)
    return [{k: (row[k] or "") for k in PERSONS_HEADER} for row in rows]


def write_csv_safely(path, header, rows):
    """Write to a temporary file first, then replace, so a crash never leaves a half-written file."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)


def id_number(person_id):
    return int(person_id[1:])


# ---------------------------------------------------------------------------
# Window
# ---------------------------------------------------------------------------
class TagApp:
    def __init__(self, root, source, out, photos, tags, persons):
        self.root = root
        self.source = source
        self.tags_path = out / TAGS_FILE
        self.persons_path = out / PERSONS_FILE
        self.photos = photos              # photo_id -> [paths]
        self.tags = tags                  # photo_id -> row (all rows of face_tags.csv, as last saved)
        self.names = {pid: parse_names(tags[pid]["person_names"]) if pid in tags else []
                      for pid in photos}  # photo_id -> [names] for the photos in --source
        self.persons = persons            # list of person rows (dicts with PERSONS_HEADER keys)
        self.dirty = False
        self.current = None               # photo_id shown on the right
        self.current_person = None        # person_id in the Persons editor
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

        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True)
        self.build_photos_tab()
        self.build_persons_tab()
        self.tabs.bind("<<NotebookTabChanged>>", self.on_tab_changed)

        self.sync_persons()  # persons created here for names already in face_tags.csv count as a change
        self.refresh_persons_table()
        first = self.table.get_children()
        if first:
            self.table.selection_set(first[0])
            self.table.focus(first[0])

    # =======================================================================
    # Photos tab
    # =======================================================================
    def build_photos_tab(self):
        panes = ttk.PanedWindow(self.tabs, orient="horizontal")
        self.tabs.add(panes, text="Photos")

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

        right = ttk.Frame(panes, padding=6)
        panes.add(right, weight=2)
        self.file_label = ttk.Label(right, text="", wraplength=700, justify="left")
        self.file_label.pack(side="bottom", fill="x", pady=(6, 0))
        self.image_label = ttk.Label(right, anchor="center")
        self.image_label.pack(fill="both", expand=True)
        self.image_label.bind("<Configure>", lambda e: self.render_image())

        for pid, paths in sorted(self.photos.items(), key=lambda item: item[1][0].name.casefold()):
            self.table.insert("", "end", iid=pid, values=(self.display_name(pid), format_names(self.names[pid])))
        self.table.bind("<<TreeviewSelect>>", self.on_select)

    def display_name(self, pid):
        paths = self.photos[pid]
        name = paths[0].name
        return f"{name} ({len(paths)})" if len(paths) > 1 else name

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
            self.sync_persons()
            self.refresh_persons_table()
        self.table.set(self.current, "persons", format_names(names))
        self.update_status()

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

    # =======================================================================
    # Persons tab
    # =======================================================================
    def build_persons_tab(self):
        frame = ttk.Frame(self.tabs, padding=6)
        self.tabs.add(frame, text="Persons")

        cols = ("person_id", "fullname", "first_name", "last_name", "birth_date", "photos")
        titles = ("ID", "Full name", "First name", "Last name", "Birth date", "Photos")
        widths = (70, 220, 150, 150, 100, 80)
        self.ptable = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        for col, title, width in zip(cols, titles, widths):
            self.ptable.heading(col, text=title)
            self.ptable.column(col, width=width, anchor="w")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.ptable.yview)
        self.ptable.configure(yscrollcommand=scroll.set)
        self.ptable.bind("<<TreeviewSelect>>", self.on_person_select)

        editor = ttk.Frame(frame)
        self.pvars = {k: tk.StringVar() for k in ("fullname", "first_name", "last_name", "birth_date")}
        labels = (("fullname", "Full name"), ("first_name", "First name"), ("last_name", "Last name"),
                  ("birth_date", "Birth date (YYYY-MM-DD)"))
        for col, (key, text) in enumerate(labels):
            ttk.Label(editor, text=text).grid(row=0, column=col, sticky="w", padx=(0, 6))
            field = ttk.Entry(editor, textvariable=self.pvars[key], width=26 if key == "fullname" else 18)
            field.grid(row=1, column=col, sticky="we", padx=(0, 6))
            field.bind("<Return>", lambda e: self.apply_person())
        ttk.Button(editor, text="Apply", command=self.apply_person).grid(row=1, column=4, padx=(0, 6))
        self.delete_button = ttk.Button(editor, text="Delete person", command=self.delete_person,
                                        state="disabled")
        self.delete_button.grid(row=1, column=5, padx=(0, 6))
        ttk.Button(editor, text="Save", command=self.save).grid(row=1, column=6)
        ttk.Label(editor, text="⚠ = not in any tag (can be deleted). Renaming a person renames them "
                               "in every tag.", foreground="gray").grid(row=2, column=0, columnspan=7,
                                                                        sticky="w", pady=(6, 0))

        editor.pack(side="bottom", fill="x", pady=(6, 0))
        scroll.pack(side="right", fill="y")
        self.ptable.pack(side="left", fill="both", expand=True)

    def tagged_name_lists(self):
        """Every tag's list of names: photos in --source (live) + rows tagged from other folders."""
        lists = [self.names[pid] for pid in self.table.get_children()]
        lists += [parse_names(row["person_names"]) for pid, row in self.tags.items() if pid not in self.photos]
        return lists

    def usage(self):
        """{name key: number of photos} over all tags."""
        counts = {}
        for names in self.tagged_name_lists():
            for name in names:
                counts[name_key(name)] = counts.get(name_key(name), 0) + 1
        return counts

    def find_person(self, key):
        return next((p for p in self.persons if name_key(p["fullname"]) == key), None)

    def sync_persons(self):
        """Create a person for every tagged name that has none yet (ADR 0015). Never deletes."""
        for names in self.tagged_name_lists():
            for name in names:
                if self.find_person(name_key(name)) is None:
                    n = max((id_number(p["person_id"]) for p in self.persons), default=0) + 1
                    first, last = split_fullname(name)
                    self.persons.append({"person_id": f"p{n:04d}", "fullname": name, "first_name": first,
                                         "last_name": last, "birth_date": ""})
                    self.dirty = True

    def refresh_persons_table(self):
        counts = self.usage()
        selected = self.current_person
        self.ptable.delete(*self.ptable.get_children())
        for p in sorted(self.persons, key=lambda p: id_number(p["person_id"])):
            used = counts.get(name_key(p["fullname"]), 0)
            self.ptable.insert("", "end", iid=p["person_id"],
                               values=(p["person_id"], p["fullname"], p["first_name"], p["last_name"],
                                       p["birth_date"], used if used else "0 ⚠"))
        if selected and self.ptable.exists(selected):
            self.ptable.selection_set(selected)
        self.update_status()

    def on_tab_changed(self, _event=None):
        self.apply_entry()

    def on_person_select(self, _event=None):
        selected = self.ptable.selection()
        if not selected or selected[0] == self.current_person:
            return
        if self.current_person and self.person_fields_changed() and not self.apply_person():
            self.ptable.selection_set(self.current_person)  # stay until the edit is fixed
            return
        self.current_person = selected[0]
        p = self.get_person(self.current_person)
        for key, var in self.pvars.items():
            var.set(p[key])
        used = self.usage().get(name_key(p["fullname"]), 0)
        self.delete_button.config(state="normal" if used == 0 else "disabled")

    def get_person(self, person_id):
        return next(p for p in self.persons if p["person_id"] == person_id)

    def person_fields_changed(self):
        if not self.current_person or self.find_person_by_id(self.current_person) is None:
            return False
        p = self.get_person(self.current_person)
        return any(clean_name(var.get()) != p[key] for key, var in self.pvars.items())

    def find_person_by_id(self, person_id):
        return next((p for p in self.persons if p["person_id"] == person_id), None)

    def apply_person(self):
        """Apply the editor fields to the selected person. Returns False if refused."""
        if not self.current_person:
            return True
        p = self.get_person(self.current_person)
        fullname = clean_name(self.pvars["fullname"].get())
        first = clean_name(self.pvars["first_name"].get())
        last = clean_name(self.pvars["last_name"].get())
        birth = self.pvars["birth_date"].get().strip()
        if not fullname:
            messagebox.showerror("Person", "The full name cannot be empty.")
            return False
        if NAME_SEPARATOR in fullname:
            messagebox.showerror("Person", f"A name cannot contain '{NAME_SEPARATOR}'.")
            return False
        other = self.find_person(name_key(fullname))
        if other is not None and other is not p:
            messagebox.showerror("Person", f"{other['person_id']} already has this name. "
                                           "Merging two persons is not supported yet.")
            return False
        problem = birth_date_problem(birth)
        if problem:
            messagebox.showerror("Birth date", problem)
            return False

        if fullname != p["fullname"] and (first, last) == split_fullname(p["fullname"]):
            first, last = split_fullname(fullname)  # still the automatic split: re-split the new name
        new = {"person_id": p["person_id"], "fullname": fullname, "first_name": first,
               "last_name": last, "birth_date": birth}
        if new == p:
            return True
        if fullname != p["fullname"]:
            self.rename_in_tags(p["fullname"], fullname)
        p.update(new)
        self.dirty = True
        self.refresh_persons_table()
        for key, var in self.pvars.items():
            var.set(p[key])
        return True

    def rename_in_tags(self, old, new):
        """Replace a name (ignoring case) in every tag: photos in --source and rows from other folders."""
        key = name_key(old)

        def renamed(names):
            return parse_names(format_names([new if name_key(n) == key else n for n in names]))

        for pid in self.photos:
            if any(name_key(n) == key for n in self.names[pid]):
                self.names[pid] = renamed(self.names[pid])
                self.table.set(pid, "persons", format_names(self.names[pid]))
        for pid, row in self.tags.items():
            if pid not in self.photos:
                row["person_names"] = format_names(renamed(parse_names(row["person_names"])))
        if self.current:
            self.entry.delete(0, "end")
            self.entry.insert(0, format_names(self.names[self.current]))

    def delete_person(self):
        if not self.current_person:
            return
        p = self.get_person(self.current_person)
        if self.usage().get(name_key(p["fullname"]), 0):
            return  # still tagged: the button is disabled, this is only a safety net
        if not messagebox.askyesno("Delete person", f"Delete {p['person_id']} {p['fullname']}?"):
            return
        self.persons.remove(p)
        self.current_person = None
        for var in self.pvars.values():
            var.set("")
        self.delete_button.config(state="disabled")
        self.dirty = True
        self.refresh_persons_table()

    # =======================================================================
    # Save, close, status
    # =======================================================================
    def save(self):
        self.apply_entry()
        if self.person_fields_changed() and not self.apply_person():
            return False
        rows = {pid: row for pid, row in self.tags.items() if pid not in self.photos}  # other folders
        for pid in self.photos:
            if self.names[pid]:
                rows[pid] = {"photo_id": pid, "file_name": self.photos[pid][0].name,
                             "person_names": format_names(self.names[pid])}
        rows = {pid: row for pid, row in rows.items() if row["person_names"]}
        # Keep the existing file order; new photos go at the end.
        ordered = [rows[pid] for pid in self.tags if pid in rows]
        ordered += [row for pid, row in rows.items() if pid not in self.tags]
        persons = sorted(self.persons, key=lambda p: id_number(p["person_id"]))
        try:
            write_csv_safely(self.tags_path, TAGS_HEADER, ordered)
            write_csv_safely(self.persons_path, PERSONS_HEADER, persons)
        except OSError as e:
            messagebox.showerror("Save failed", f"Could not write the CSV files ({type(e).__name__}).")
            return False
        self.tags = {row["photo_id"]: row for row in ordered}
        self.dirty = False
        self.update_status(saved=True)
        return True

    def on_close(self):
        self.apply_entry()
        if self.person_fields_changed() and not self.apply_person():
            return
        if self.dirty:
            answer = messagebox.askyesnocancel("Unsaved changes", "Save changes before closing?")
            if answer is None:
                return
            if answer and not self.save():
                return
        self.root.destroy()

    def update_status(self, saved=False):
        tagged = sum(1 for names in self.names.values() if names)
        no_birth = sum(1 for p in self.persons if not p["birth_date"])
        state = "saved" if saved else ("unsaved changes" if self.dirty else "no changes")
        self.status.set(f"{len(self.photos)} photos, {tagged} tagged  |  {len(self.persons)} persons, "
                        f"{no_birth} without birth date  |  {self.tags_path.parent}  |  {state}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def parse_args(argv):
    p = argparse.ArgumentParser(description="Tag the persons in each photo (writes face_tags.csv, persons.csv).")
    p.add_argument("--source", required=True, help="folder with the photos (searched recursively)")
    p.add_argument("--out", required=True, help="folder for face_tags.csv and persons.csv (e.g. data\\test)")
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
        persons = read_persons(out / PERSONS_FILE)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    print("Hashing files...")
    photos = collect_photos(source)
    print(f"{len(photos)} unique photos; {len(tags)} tagged photos, {len(persons)} persons in --out.")

    root = tk.Tk()
    TagApp(root, source, out, photos, tags, persons)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
