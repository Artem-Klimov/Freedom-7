"""Per-flight folders and backward-compatible input lookup."""
import csv
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"


def create_run_prefix(kind, cutoff, *, runs_dir=RUNS, stamp=None, pending=False):
    """Reserve a unique flight directory; return the prefix for its files."""
    stamp = stamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    label = "unknown" if cutoff is None else f"{float(cutoff):g}s"
    stem = f"{kind}-{stamp}"
    runs_dir.mkdir(parents=True, exist_ok=True)
    for i in range(1000):
        name = stem if i == 0 else f"{stem}-{i:02d}"
        final_folder = runs_dir / f"{name}-cutoff-{label}"
        pending_folder = final_folder.with_name(final_folder.name + "-incomplete")
        if final_folder.exists() or pending_folder.exists():
            continue
        folder = pending_folder if pending else final_folder
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        return folder / name
    raise FileExistsError(f"Cannot reserve a unique run for {stem}")


def flight_completed(events_path):
    """A touchdown without an abort is required, not just an exit code."""
    try:
        with Path(events_path).open(encoding="utf-8-sig", newline="") as file:
            events = list(csv.DictReader(file))
    except (OSError, csv.Error, UnicodeError):
        return False
    return (any(row.get("event") == "touchdown" and row.get("detail") in {"landed", "splashed"}
                for row in events) and not any(row.get("event") == "abort" for row in events))


def finalize_run_prefix(prefix, events_path, *, successful):
    """Remove the incomplete marker only after a confirmed successful flight."""
    prefix = Path(prefix)
    folder = prefix.parent
    if not successful or not flight_completed(events_path) or not folder.name.endswith("-incomplete"):
        return prefix
    finished = folder.with_name(folder.name.removesuffix("-incomplete"))
    if finished.exists():
        raise FileExistsError(f"Refusing to overwrite flight directory: {finished}")
    folder.rename(finished)
    return finished / prefix.name


def resolve_run_file(value, suffix="-telemetry.csv", *, runs_dir=RUNS):
    """Accept a file, run folder, old prefix or old flat relative path."""
    path = Path(value)
    if path.is_file():
        return path.resolve()
    for folder in (path, runs_dir / path.name, runs_dir / (path.name + "-incomplete")):
        if folder.is_dir():
            candidates = sorted(folder.glob(f"*{suffix}"))
            if len(candidates) == 1:
                return candidates[0].resolve()
            raise ValueError(f"Expected exactly one {suffix} in {folder}, got {len(candidates)}")
    name = path.name if path.name.endswith(suffix) else path.name + suffix
    candidates = sorted(runs_dir.rglob(name))
    if len(candidates) == 1:
        return candidates[0].resolve()
    if candidates:
        raise ValueError(f"Ambiguous run: {value}; specify the full path")
    raise FileNotFoundError(f"Cannot find run file: {value}")
