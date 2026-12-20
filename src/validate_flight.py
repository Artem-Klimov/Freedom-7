"""Run one KSP check with fresh telemetry and a snapshot of script versions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime

import autopilot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launch", action="store_true", help="actually launch; otherwise check only")
    parser.add_argument("--cutoff", type=float, default=100)
    parser.add_argument("--guidance", choices=("sas",), default="sas")
    args = parser.parse_args()
    flight_args = ["--cutoff", str(args.cutoff), "--ascent-guidance", args.guidance]
    autopilot.parse_args(flight_args)
    root = Path(__file__).resolve().parents[1]
    source = root / "src"
    if not args.launch:
        return subprocess.call([sys.executable, str(source / "autopilot.py"), *flight_args])

    prefix = root / "runs" / ("validation-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    csv_path = Path(str(prefix) + "-telemetry.csv")
    events_path = Path(str(prefix) + "-events.csv")
    log_path = Path(str(prefix) + "-recorder.log")
    metadata_path = Path(str(prefix) + "-run.json")
    metadata = {
        "guidance": args.guidance, "requested_cutoff_s": args.cutoff,
        "telemetry": csv_path.name, "events": events_path.name,
        "script_sha256": {"src/" + name: hashlib.sha256((source / name).read_bytes()).hexdigest()
                          for name in ("autopilot.py", "telemetry.py", "validate_flight.py")},
        "started_at": datetime.now().astimezone().isoformat(),
    }
    csv_path.parent.mkdir(exist_ok=True)
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    print(f"Validation: {prefix.name}", flush=True)
    with log_path.open("x", encoding="utf-8") as recorder_log:
        recorder = subprocess.Popen(
            [sys.executable, str(source / "telemetry.py"), "--out", str(csv_path)],
            cwd=root, env=env, stdout=recorder_log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 15
            while not csv_path.exists() or csv_path.stat().st_size < 500:
                if recorder.poll() is not None:
                    raise RuntimeError(f"Telemetry did not start. See {log_path}")
                if time.monotonic() > deadline:
                    raise RuntimeError("Telemetry startup timed out; launch cancelled")
                time.sleep(0.2)
            code = subprocess.call(
                [sys.executable, str(source / "autopilot.py"), "--launch", *flight_args,
                 "--events", str(events_path), "--status-interval", "3"], cwd=root, env=env)
            metadata["autopilot_exit_code"] = code
            time.sleep(1)
            return code
        finally:
            if recorder.poll() is None:
                recorder.terminate()
                recorder.wait(timeout=10)
            metadata["finished_at"] = datetime.now().astimezone().isoformat()
            metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
