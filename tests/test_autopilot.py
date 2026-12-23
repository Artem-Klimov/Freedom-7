"""Проверить выбор времени отсечки до запуска без подключения к KSP."""
import contextlib
import io
import math
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import autopilot
import telemetry


# Тесты ввода и условия отсечки по таймеру без запуска настоящей игры.
class CutoffSelectionTests(unittest.TestCase):
    def select(self, argv, answers):
        args = autopilot.parse_args(argv)
        with patch("builtins.input", side_effect=answers) as prompt:
            with contextlib.redirect_stdout(io.StringIO()):
                autopilot.choose_cutoff(args)
        return args, prompt

    def test_launch_without_cutoff_asks(self):
        args, prompt = self.select(["--launch"], ["115"])
        self.assertEqual(args.cutoff, 115)
        prompt.assert_called_once()

    def test_decimal_comma(self):
        args, _ = self.select(["--launch"], [" 115,5 "])
        self.assertEqual(args.cutoff, 115.5)

    def test_empty_input_keeps_previous_default(self):
        args, _ = self.select(["--launch"], [""])
        self.assertEqual(args.cutoff, 105)

    def test_invalid_input_retries_including_nonfinite_numbers(self):
        answers = ["abc", "29", "161", "nan", "inf", "-inf", "115"]
        args, prompt = self.select(["--launch"], answers)
        self.assertEqual(args.cutoff, 115)
        self.assertEqual(prompt.call_count, len(answers))

    def test_limits_are_accepted(self):
        for value in ("30", "160"):
            with self.subTest(value=value):
                args, _ = self.select(["--launch"], [value])
                self.assertEqual(args.cutoff, float(value))

    def test_explicit_cutoff_does_not_ask(self):
        args, prompt = self.select(["--launch", "--cutoff", "115.5"], [])
        self.assertEqual(args.cutoff, 115.5)
        prompt.assert_not_called()

    def test_readonly_preflight_does_not_ask(self):
        args, prompt = self.select([], [])
        self.assertFalse(args.launch)
        self.assertEqual(args.cutoff, 105)
        prompt.assert_not_called()

    def test_removed_cutoff_modes_are_rejected(self):
        for option in (["--apogee-cutoff"], ["--apogee-km", "187.5"], ["--timed-cutoff"]):
            with self.subTest(option=option), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    autopilot.parse_args(option)

    def test_no_input_aborts_before_ksp_connection(self):
        with patch("sys.argv", ["autopilot.py", "--launch"]):
            with patch("builtins.input", side_effect=EOFError):
                with patch.dict("sys.modules", {"krpc": unittest.mock.Mock()}) as modules:
                    with contextlib.redirect_stdout(io.StringIO()):
                        with contextlib.redirect_stderr(io.StringIO()):
                            self.assertEqual(autopilot.main(), 1)
                    modules["krpc"].connect.assert_not_called()

    def test_selected_timer(self):
        args, _ = self.select(["--launch"], ["115"])
        self.assertIsNone(autopilot.cutoff_reason(args, 114.99))
        self.assertEqual(autopilot.cutoff_reason(args, 115), "timer")
        self.assertEqual(autopilot.cutoff_reason(args, 115.2), "timer")

    def test_no_cutoff_before_timer(self):
        args, _ = self.select(["--launch"], ["115"])
        self.assertIsNone(autopilot.cutoff_reason(args, 90))


# Проверки имитаций управления: SAS до зажигания, сохранение контроллера и очистка команд при
# остановке.
class AscentGuidanceTests(unittest.TestCase):
    def test_same_vessel_rebind_keeps_engaged_controller(self):
        mission = autopilot.Mission.__new__(autopilot.Mission)
        mission.vessel = object()
        pilot = object()
        mission.pilot = pilot
        mission.bind(mission.vessel)
        self.assertIs(mission.pilot, pilot)

    def prepare(self, initial_sas=True):
        mission = autopilot.Mission.__new__(autopilot.Mission)
        control = SimpleNamespace(throttle=1, pitch=0.4, yaw=-0.3, roll=0.5,
                                  sas=initial_sas, rcs=True)
        mission.vessel = SimpleNamespace(control=control)
        mission.local_frame = object()
        mission.space = SimpleNamespace(SASMode=SimpleNamespace(stability_assist="stability"))
        mission.pilot = unittest.mock.Mock()
        snapshots = []
        mission.pilot.engage.side_effect = lambda: snapshots.append(
            (control.throttle, control.sas, control.pitch, control.yaw, control.roll)
        )
        mission.prepare_ascent()
        return mission, snapshots

    def test_sas_guidance_is_ready_before_ignition(self):
        mission, snapshots = self.prepare()
        self.assertEqual(snapshots, [])
        control = mission.vessel.control
        self.assertEqual((control.throttle, control.pitch, control.yaw, control.roll), (0, 0, 0, 0))
        self.assertTrue(control.sas)
        mission.pilot.disengage.assert_called_once()
        self.assertFalse(control.rcs)

    def test_sas_is_enabled_even_if_initially_off(self):
        mission, snapshots = self.prepare(initial_sas=False)
        self.assertEqual(snapshots, [])
        self.assertTrue(mission.vessel.control.sas)
        self.assertEqual(mission.vessel.control.sas_mode, "stability")
        self.assertEqual(mission.vessel.control.throttle, 0)

    def test_removed_ascent_options_are_rejected(self):
        for option in (["--ascent-guidance", "vertical"], ["--ascent-guidance", "sas"],
                       ["--pitch", "85"], ["--heading", "105"]):
            with self.subTest(option=option), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    autopilot.parse_args(option)

    def test_capsule_autopilot_switches_from_sas(self):
        mission, snapshots = self.prepare()
        mission.engage_capsule_autopilot()
        self.assertFalse(mission.vessel.control.sas)
        self.assertIs(mission.pilot.reference_frame, mission.local_frame)
        mission.pilot.engage.assert_called_once()
        self.assertEqual(len(snapshots), 1)

    def test_release_clears_steering_commands(self):
        mission, _ = self.prepare()
        control = mission.vessel.control
        control.pitch, control.yaw, control.roll = -1, 1, 0.6
        control.throttle = 1
        mission.release()
        self.assertEqual((control.throttle, control.pitch, control.yaw, control.roll), (0, 0, 0, 0))
        self.assertTrue(control.sas)


# Проверяем соответствие потоков kRPC схеме CSV, в том числе расположение столбцов ресурсов.
class TelemetrySchemaTests(unittest.TestCase):
    def test_attitude_columns_keep_existing_resources_in_place(self):
        flight = SimpleNamespace(mean_altitude=1000, vertical_speed=10, speed=12,
                                 g_force=1.5, latitude=0.1, longitude=30,
                                 pitch=-20, heading=270, roll=80, angle_of_attack=45)
        attitude = SimpleNamespace(pitch=89, heading=105, roll=2, angle_of_attack=3)
        frame = object()
        surface_frame = object()
        vessel = SimpleNamespace(control=SimpleNamespace(current_stage=7, pitch=0.1, yaw=-0.2, roll=0.3),
                                 situation="flying", mass=10000, thrust=140000,
                                 orbit=SimpleNamespace(body=SimpleNamespace(reference_frame=frame)),
                                 surface_reference_frame=surface_frame,
                                 resources=SimpleNamespace(amount=lambda name: {"LiquidFuel": 500, "Oxidizer": 600}[name]),
                                 flight=lambda reference: attitude if reference is surface_frame else flight)

        class Connection:
            def add_stream(self, fn, *args):
                return lambda: fn(*args)

        values = [stream() for stream in telemetry.vessel_streams(Connection(), vessel)]
        row = dict(zip(telemetry.FIELDS, [0, 100, *values]))
        self.assertEqual(len(values) + 2, len(telemetry.FIELDS))
        self.assertEqual(row["liquid_fuel_units"], 500)
        self.assertEqual(row["oxidizer_units"], 600)
        self.assertEqual(row["pitch_deg"], 89)
        self.assertEqual(row["heading_deg"], 105)
        self.assertEqual(row["roll_deg"], 2)
        self.assertEqual(row["angle_of_attack_deg"], 3)
        self.assertEqual(row["pitch_input"], 0.1)
        self.assertEqual(row["yaw_input"], -0.2)
        self.assertEqual(row["roll_input"], 0.3)


# Проверка вывода, единиц, ограничения частоты, измерения крена и журналирования отказов на
# имитациях.
class ConsoleTelemetryTests(unittest.TestCase):
    def make_mission(self):
        mission = autopilot.Mission.__new__(autopilot.Mission)
        mission.zero = 100
        mission.expected_stage = 7
        mission.next_status_wall = 0
        mission.args = autopilot.parse_args([])
        mission.flight = SimpleNamespace(mean_altitude=2000, vertical_speed=120,
                                        speed=125, g_force=1.4)
        mission.attitude = SimpleNamespace(pitch=88, roll=2, angle_of_attack=3)
        mission.pilot = SimpleNamespace(error=2)
        mission.body_frame = object()
        mission.space = SimpleNamespace(transform_direction=lambda vector, source, target: vector)
        mission.vessel = SimpleNamespace(
            control=SimpleNamespace(throttle=1, pitch=0.1, yaw=-0.2, roll=0.3), thrust=140000,
            reference_frame=object(), angular_velocity=lambda frame: (0, math.pi / 6, 0),
            resources=SimpleNamespace(amount=lambda resource: 500 if resource == "LiquidFuel" else 600))
        return mission

    def test_status_uses_local_pitch_and_readable_units(self):
        mission = self.make_mission()
        output = io.StringIO()
        with patch("time.monotonic", return_value=10):
            with contextlib.redirect_stdout(output):
                mission.print_status(112)
        text = output.getvalue()
        for expected in ["T+12,0", "h=2.00", "+120.0", "125.0", "88.0°", "1.40 g",
                         "100%", "140.0", "500.0/600.0", "ошибка автопилота=2.0°"]:
            self.assertIn(expected, text)
        self.assertIn("+30.0°/с", text)
        self.assertIn("тангаж/рыскание/крен=+0.10/-0.20/+0.30", text)

    def test_status_is_rate_limited(self):
        mission = self.make_mission()
        output = io.StringIO()
        with patch("time.monotonic", side_effect=[10, 10.1, 11]):
            with contextlib.redirect_stdout(output):
                mission.print_status(112)
                mission.print_status(112.1)
                mission.print_status(113)
        self.assertEqual(len(output.getvalue().splitlines()), 2)

    def test_roll_rate_is_measured_before_rotating_into_vessel_axes(self):
        mission = self.make_mission()
        mission.vessel.angular_velocity = unittest.mock.Mock(return_value=(0.1, 0.2, 0.3))
        mission.space.transform_direction = unittest.mock.Mock(return_value=(0, math.pi / 6, 0))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            mission.print_status(112)
        mission.vessel.angular_velocity.assert_called_once_with(mission.body_frame)
        mission.space.transform_direction.assert_called_once_with(
            (0.1, 0.2, 0.3), mission.body_frame, mission.vessel.reference_frame)
        self.assertIn("+30.0°/с", output.getvalue())

    def test_disengaged_autopilot_does_not_break_console(self):
        mission = self.make_mission()
        autopilot_error = unittest.mock.PropertyMock(side_effect=RuntimeError("Автопилот не включён"))
        mission.pilot = unittest.mock.Mock()
        type(mission.pilot).error = autopilot_error
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            mission.print_status(112)
        self.assertIn("ошибка автопилота=—", output.getvalue())

    def test_abort_can_be_logged_without_vessel_telemetry(self):
        mission = self.make_mission()
        mission.space = SimpleNamespace(ut=112)
        mission.flight = None
        mission.writer = unittest.mock.Mock()
        mission.output = unittest.mock.Mock()
        with contextlib.redirect_stdout(io.StringIO()):
            mission.event("abort", "lost climb")
        mission.writer.writerow.assert_called_once_with([12, "abort", "", "", "", "", 7, "lost climb"])

    def test_prelaunch_log_includes_guidance_and_selected_time(self):
        mission = self.make_mission()
        control = SimpleNamespace(current_stage=8)
        control.activate_next_stage = lambda: setattr(control, "current_stage", 7)
        mission.vessel.control = control
        mission.space = SimpleNamespace(active_vessel=mission.vessel)
        mission.expected_stage = 8
        mission.event = unittest.mock.Mock()
        mission.stage(7, "liftoff_command", "ascent_guidance=sas; cutoff_s=100")
        mission.event.assert_called_once_with("liftoff_command", "ascent_guidance=sas; cutoff_s=100")
        self.assertEqual(mission.expected_stage, 7)

    def test_invalid_console_interval_is_rejected(self):
        for value in ("0", "-1", "nan", "inf", "61"):
            with self.subTest(value=value):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        autopilot.parse_args(["--status-interval", value])


if __name__ == "__main__":
    unittest.main()
