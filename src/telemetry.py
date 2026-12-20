"""Record the active KSP flight over localhost. See README.md."""
import argparse
import csv
from datetime import datetime
from pathlib import Path
import time

FIELDS = (
    "t_s", "ut_s", "stage", "situation", "altitude_m", "vertical_speed_m_s",
    "surface_speed_m_s", "g_force_g", "latitude_deg", "longitude_deg",
    "mass_kg", "thrust_n", "liquid_fuel_units", "oxidizer_units",
    "pitch_deg", "heading_deg", "roll_deg", "angle_of_attack_deg",
    "pitch_input", "yaw_input", "roll_input",
)
END = {"splashed", "landed"}

def vessel_streams(conn, vessel):
    flight = vessel.flight(vessel.orbit.body.reference_frame)
    attitude = vessel.flight(vessel.surface_reference_frame)
    resources = vessel.resources
    streams = []
    for target, prop in (
        (vessel.control, "current_stage"), (vessel, "situation"),
        (flight, "mean_altitude"), (flight, "vertical_speed"),
        (flight, "speed"), (flight, "g_force"), (flight, "latitude"),
        (flight, "longitude"), (vessel, "mass"), (vessel, "thrust"),
    ):
        streams.append(conn.add_stream(getattr, target, prop))
    for resource in ("LiquidFuel", "Oxidizer"):
        streams.append(conn.add_stream(resources.amount, resource))
    for prop in ("pitch", "heading", "roll", "angle_of_attack"):
        streams.append(conn.add_stream(getattr, attitude, prop))
    for prop in ("pitch", "yaw", "roll"):
        streams.append(conn.add_stream(getattr, vessel.control, prop))
    return streams

def record(conn, writer, output, frequency):
    space = conn.space_center
    vessel = space.active_vessel
    ut = conn.add_stream(getattr, space, "ut")
    streams = vessel_streams(conn, vessel)
    started = None
    previous_ut = None
    situation_before = None
    print(f"Recording {vessel.name}. Launch when ready. Ctrl+C stops recording.", flush=True)
    while True:
        active = space.active_vessel
        if active != vessel:
            for stream in streams:
                stream.remove()
            vessel = active
            streams = vessel_streams(conn, vessel)
            print(f"Tracking {vessel.name}", flush=True)
        now = ut()
        if now != previous_ut:
            stage, situation, *values = [stream() for stream in streams]
            state = situation.name.lower()
            if started is None:
                started = now
            writer.writerow([round(now-started, 4), round(now, 4), stage, state, *values])
            output.flush()
            if situation_before is not None and situation_before not in END and state in END:
                if state == "splashed" or now-started > 15:
                    print(f"Flight ended: {state}.", flush=True)
                    return
            situation_before = state
            previous_ut = now
        time.sleep(1 / frequency)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hz", type=float, default=5)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not 0 < args.hz <= 20:
        parser.error("--hz must be greater than 0 and no more than 20")
    path = args.out or Path(__file__).resolve().parents[1] / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S.csv")
    try:
        import krpc
    except ImportError:
        parser.exit(1, "Install the kRPC Python client: python -m pip install krpc==0.5.4\n")
    try:
        conn = krpc.connect(name="Freedom 7 telemetry", address="127.0.0.1")
    except OSError as error:
        parser.exit(1, f"Cannot connect to kRPC. Start its server in KSP and retry. {error}\n")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="") as output:
            print(f"CSV: {path.resolve()}", flush=True)
            writer = csv.writer(output)
            writer.writerow(FIELDS)
            record(conn, writer, output, args.hz)
    except KeyboardInterrupt:
        print("\nRecording stopped. The CSV is saved.")
    except FileExistsError:
        parser.exit(1, f"Output already exists: {path}\n")
    finally:
        conn.close()

if __name__ == "__main__":
    main()
