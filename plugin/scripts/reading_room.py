"""
The folder ideators are given to read: a copy of its board with the held-out results taken out.

  <room>/   evolution.csv, BRIEF, notes, findings, candidate code, shared/ (the parent folder), ideas/<ID>.txt

It is READ_ROOT/boards/<board>/ for the evolve-ideate skill. A board with a launcher of its own gives its
models one folder to read, the one it passes as --out, so for those it is `room/` beside --out.

There are no price or equity files in it. The board itself is never changed. Nothing stops a model that
runs code from opening the board or its prices for the held-out years; the prompt tells it not to.
"""

import csv
import fcntl
import hashlib
import json
import multiprocessing
import os
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import holdout as rules
from idea_history import load_ideas, outcome, write_lookup
from notes_filter import NOTES_FILE, shown_notes

READ_ROOT = Path(os.environ.get("EVOLVE_READ_ROOT", "/tmp/evolve-read"))
SKILL_RUNS = Path("/tmp/evolve-ideate")  # where skills/evolve-ideate puts --out
# "../RULES.md": a text file of the parent folder that the BRIEF or the caller sends ideators to. The session's
# own instruction files are not for them, and quote results in ways the filter can miss.
PARENT_FILE = re.compile(r"(?<![\w/.])\.\./(?!CLAUDE|AGENTS)([\w-][\w.-]*\.(?:md|txt))\b")
FINDINGS_FILE, SEEN_FILE = "findings.jsonl", ".seen.json"


def board_folder(ws, out=None):
    if out and "EVOLVE_READ_ROOT" not in os.environ and SKILL_RUNS.resolve() not in Path(out).resolve().parents:
        return Path(out).resolve().parent / "room"
    path = str(ws.evolution_dir)
    return READ_ROOT / "boards" / f"{ws.evolution_dir.name}-{hashlib.sha256(path.encode()).hexdigest()[:6]}"


def _write(path, text):
    """Replace `path` whole: an ideator may be reading it."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    tmp.write_text(text)
    os.replace(tmp, path)


def _clone(files, folder):
    """Copy unchanged files. `cp -c` shares their blocks on a Mac, so 1,700 candidates take no space."""
    flag = ["-c"] if sys.platform == "darwin" else []
    for i in range(0, len(files), 200):
        subprocess.run(["cp", *flag, *map(str, files[i:i + 200]), str(folder)], check=True)


def _cleaned(holdout, src):
    """`src` with held-out results taken out, or None when it has none."""
    text = src.read_text(errors="replace")
    clean = holdout.redact_code(text)
    return None if clean == text else clean


def _copy_code(sources, folder, holdout):
    """Bring `folder` up to date with the Python files `sources`; only new or changed ones are read."""
    folder.mkdir(parents=True, exist_ok=True)
    seen_path = folder / SEEN_FILE
    try:
        seen = json.loads(seen_path.read_text())
    except (OSError, json.JSONDecodeError):
        seen = {}
    version = hashlib.sha256(Path(rules.__file__).read_bytes()).hexdigest()[:12]
    now, plain, changed = {}, [], []
    for src in sources:
        stat = src.stat()
        now[src.name] = [stat.st_mtime_ns, stat.st_size, holdout.years, version]
        if seen.get(src.name) != now[src.name] or not (folder / src.name).exists():
            changed.append(src)
    if len(changed) > 100:  # a board's first time: 12,000 files take 8 minutes on one core
        # A Mac starts workers by running the caller's own script again, and launchers with no __main__ guard then hang.
        with ProcessPoolExecutor(mp_context=multiprocessing.get_context("fork")) as pool:
            cleaned = list(pool.map(partial(_cleaned, holdout), changed, chunksize=20))
    else:
        cleaned = [_cleaned(holdout, src) for src in changed]
    for src, clean in zip(changed, cleaned):
        if clean is None:
            plain.append(src)
        else:
            _write(folder / src.name, clean)
    _clone(plain, folder)
    for gone in set(seen) - set(now):
        (folder / gone).unlink(missing_ok=True)
    _write(seen_path, json.dumps(now))


def clean_rows(ideas, holdout):
    """The CSV's rows without held-out columns. A candidate the holdout refused looks like any other with no score.

    A board that records no held-out result cannot have refused on one, so its refusal reasons stay.
    """
    if not holdout.recorded:
        return [{k: holdout.redact(v) if isinstance(v, str) else v for k, v in idea.items() if k} for idea in ideas]
    rows = []
    for idea in ideas:
        row = {k: v for k, v in idea.items() if k and not holdout.hidden_column(k)}
        row["description"] = holdout.redact(row["description"])
        result = outcome(idea)
        if result == "no score":
            row = {k: row[k] for k in ("id", "basedOnId", "description")} | {"performance": "", "status": result}
        rows.append(row)
    return rows


def clean_findings(findings, unscored, holdout):
    out, unscored = [], unscored if holdout.recorded else ()
    for f in findings:
        f = {k: holdout.redact(v) if k in ("description", "finding") and isinstance(v, str) else v for k, v in f.items()}
        if f.get("id") in unscored:
            f.update(performance="", status="no score")
        if (f.get("basedOnId") or "").split(",")[0].strip() in unscored:
            f["parent_performance"] = ""
        out.append(f)
    return out


def unscored_ids(ideas):
    return {idea["id"] for idea in ideas if outcome(idea) == "no score"}


def build(ws, ideas=None, extra="", out=None, lookup=write_lookup):
    """Create or refresh the board's folder and return it. Parallel branches take turns: the first does the work.

    `extra` is the text the caller adds to the prompt, which can name files too. `out` is the caller's --out.
    `lookup` writes the idea texts; ideate_branch passes its own, which launchers replace to filter more.
    """
    folder = board_folder(ws, out)
    ideas = load_ideas(ws) if ideas is None else ideas
    ws.holdout = ws.holdout.for_board(ideas)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _fill(ws, ideas, folder, extra, lookup)
    return folder


def _fill(ws, ideas, folder, extra, lookup):
    hold = ws.holdout
    _copy_code(sorted(ws.evolution_dir.glob("*.py")), folder, hold)
    if ws.output_dir != ws.evolution_dir:
        _copy_code(sorted(ws.output_dir.glob("*.py")), folder / ws.output_dir.name, hold)
    _copy_code(sorted(ws.evolution_dir.parent.glob("*.py")), folder / "shared", hold)

    rows = clean_rows(ideas, hold)
    fields = list(dict.fromkeys(k for row in rows for k in row))
    tmp = folder / f".evolution.csv.{os.getpid()}"
    with tmp.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fields)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, folder / "evolution.csv")

    for src in {ws.brief_path, ws.intents_path}:
        if src.exists():
            text = src.read_text(errors="replace")
            _write(folder / src.name, hold.redact(text))
            extra += text
    for name in set(PARENT_FILE.findall(extra)):
        src = ws.evolution_dir.parent / name
        if src.is_file():
            _write(folder / "shared" / name, hold.redact(src.read_text(errors="replace")))
    _write(folder / NOTES_FILE, shown_notes(ws))
    findings = ws.evolution_dir / FINDINGS_FILE
    if findings.exists():
        lines = [json.loads(line) for line in findings.read_text().splitlines() if line.strip()]
        _write(folder / FINDINGS_FILE, "".join(json.dumps(f) + "\n" for f in clean_findings(lines, unscored_ids(ideas), hold)))

    lookup([dict(idea, description=row["description"]) for idea, row in zip(ideas, rows)], folder / "ideas")
