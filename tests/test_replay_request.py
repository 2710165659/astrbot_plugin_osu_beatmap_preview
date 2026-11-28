import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from service.preview_request import COMMAND_TO_FMT, parse_custom_request, parse_request
from service.service_beatmap_preview import BeatmapPreviewService


class ReplayRequestTests(unittest.TestCase):
    def setUp(self):
        self.service = BeatmapPreviewService(Path(tempfile.gettempdir()))

    def build(self, request, **overrides):
        options = vars(request).copy()
        bid = options.pop("bid")
        options.pop("cli_args")
        options.pop("full_video")
        options.update(overrides)
        return self.service.build_args(bid, **options)

    def test_replay_sources_work_for_every_output_command(self):
        for command, fmt in COMMAND_TO_FMT.items():
            for tail, field, value, flag in (
                ("score=6086051920", "score_id", "6086051920", "--score-id"),
                ('user="Player Name"', "user", "Player Name", "--user"),
            ):
                with self.subTest(command=command, tail=tail):
                    request = parse_request(command, tail)
                    self.assertTrue(request.is_replay)
                    self.assertIsNone(request.bid)
                    self.assertEqual(request.fmt, fmt)
                    self.assertEqual(getattr(request, field), value)
                    args = self.build(request)
                    self.assertEqual(args[1:3], ["--type", "osr"])
                    self.assertEqual(args[args.index(flag) + 1], value)
                    self.assertNotIn("--bid", args)
                    if command == "vv":
                        self.assertEqual(request.time_points, ("preview",))
                        self.assertEqual(request.duration_time, 30.0)
                    if command in {"vgc", "vgcl"}:
                        self.assertEqual(request.config_profile, command)

    def test_username_is_literal_and_preserves_case_spaces_and_symbols(self):
        for name in ("Player Name", "MiXeD + Name", "--full t=30+60 mode=mania", "123456", "玩家 名"):
            with self.subTest(name=name):
                request = parse_request("vv", f'user="{name}"')
                self.assertEqual(request.user, name)
                self.assertIsNone(request.replay_mode)
                self.assertEqual(request.mods, ())
                self.assertFalse(request.full_video)
                self.assertEqual(request.time_points, ("preview",))
                args = self.build(request)
                self.assertEqual(args[args.index("--user") + 1], name)

    def test_query_option_order_and_contextual_defaults(self):
        for tail in (
            '4903207 user="Player Name" --recent --include-fails',
            '--include-fails user="Player Name" --recent 4903207',
        ):
            with self.subTest(tail=tail):
                request = parse_request("vg", tail)
                self.assertEqual(request.bid, "4903207")
                self.assertEqual(request.score_select, "recent")
                self.assertTrue(request.include_fails)
                args = self.build(request)
                self.assertEqual(args[args.index("--bid") + 1], "4903207")
                self.assertEqual(args[args.index("--score-select") + 1], "recent")
                self.assertIn("--include-fails", args)
        for tail in ("user=Player", "4903207 user=Player"):
            # Selection is left unset so an OCR-provided bid also changes the
            # upstream default from recent to best without plugin-side guessing.
            request = parse_request("v", tail)
            self.assertIsNone(request.score_select)
            self.assertNotIn("--score-select", self.build(request))

    def test_mode_shorthand_maps_to_query_mode_only_for_replays(self):
        for alias, mode in (("0", "osu"), ("1", "taiko"), ("2", "fruits"), ("3", "mania")):
            for command in COMMAND_TO_FMT:
                with self.subTest(alias=alias, command=command):
                    args = self.build(parse_request(command, f":{alias} user=Player"))
                    self.assertEqual(args[args.index("--mode") + 1], mode)
                    self.assertNotIn("--convert", args)
                    ordinary = self.build(parse_request(command, f":{alias} 4903207"))
                    self.assertIn("--convert", ordinary)
                    self.assertNotIn("--mode", ordinary)
        explicit = self.build(parse_request("v", "user=Player mode=MANIA"))
        self.assertEqual(explicit[explicit.index("--mode") + 1], "mania")

    def test_unified_score_links_and_plain_numeric_bid(self):
        for tail in (
            "https://osu.ppy.sh/scores/6086051920",
            "https://osu.ppy.sh/scores/6086051920/?foo=bar#section",
            "score=https://osu.ppy.sh/scores/6086051920",
        ):
            with self.subTest(tail=tail):
                request = parse_request("vv", tail)
                self.assertEqual(request.score_id, "6086051920")
                self.assertEqual(request.time_points, ("preview",))
        self.assertEqual(parse_request("v", "6086051920").bid, "6086051920")
        for tail in (
            "https://osu.ppy.sh/scores/mania/12345",
            "https://example.invalid/scores/6086051920",
        ):
            self.assertIsNone(parse_request("v", tail).score_id)

    def test_time_syntax_and_video_defaults_remain_unchanged(self):
        request = parse_request("vv", "score=6086051920 t=30+60 --bg --no-cache")
        self.assertEqual(request.time_points, ("30",))
        self.assertEqual(request.duration_time, 30.0)
        self.assertTrue(request.bg)
        self.assertTrue(request.no_cache)
        full = parse_request("vv", "user=Player --full")
        self.assertEqual(full.time_points, ())
        self.assertIsNone(full.duration_time)
        self.assertTrue(full.full_video)
        self.assertEqual(parse_request("vg", "score=1 t=10+30+50").time_points, ("10", "30", "50"))
        interval = parse_request("vp", ":3 user=Player t=30+60")
        self.assertEqual(interval.time_points, ("30",))
        self.assertEqual(interval.duration_time, 30.0)
        interval = parse_request("vgcl", "score=1 t=-2+10")
        self.assertEqual(interval.time_points, ("-2",))
        self.assertEqual(interval.gif_duration_ms, 12000)

    def test_osr_file_is_auto_detected_and_mode_mapped_after_quote_resolution(self):
        request = parse_request("vv", ":2", allow_missing_bid=True)
        path = str(Path(tempfile.gettempdir()) / "回放 with spaces.OSR")
        args = self.build(request, input_file=path)
        self.assertEqual(args[args.index("--osr-file") + 1], path)
        self.assertEqual(args[args.index("--mode") + 1], "fruits")
        self.assertNotIn("--convert", args)
        self.assertNotIn("--bid", args)
        self.assertEqual(args[args.index("--time-points") + 1], "preview")

    def test_core_receives_invalid_mods_modes_and_conflicting_sources(self):
        request = parse_request("vg", ":3 score=0 user=Player +dt+invalid --recent --include-fails")
        args = self.build(request, input_file="replay.osr")
        for flag in ("--osr-file", "--score-id", "--user", "--score-select", "--include-fails", "--mode"):
            self.assertIn(flag, args)
        self.assertEqual(request.mods, ("dt", "invalid"))
        self.assertEqual(args.count("--mod"), 2)
        self.assertIn("invalid", args)
        self.assertIn("0", args)
        empty = parse_request("vv", 'user=""')
        self.assertTrue(empty.is_replay)
        self.assertEqual(empty.user, "")
        args = self.build(empty)
        self.assertEqual(args[args.index("--user") + 1], "")

    def test_normal_source_and_custom_passthrough_are_unchanged(self):
        request = parse_request("v", ":3 4903207+4k+dt1.2 t=10+30 --no-cache")
        self.assertFalse(request.is_replay)
        args = self.build(request)
        self.assertNotIn("--type", args)
        self.assertEqual(args[args.index("--convert") + 1], "mania")
        self.assertEqual(request.mods, ("4k", "dt1.2"))
        custom = parse_custom_request('--type=osr --user="Player Name" --fmt=mp4')
        self.assertEqual(custom.cli_args, ("--type=osr", "--user=Player Name", "--fmt=mp4"))

    def test_render_forwards_replay_args_and_timeout(self):
        with patch.object(self.service, "_render", return_value={"preview-img": "preview.gif"}) as render:
            self.service.generate_from_bid(None, user="Player Name", fmt="gif", timeout=123)
        args, timeout = render.call_args.args
        self.assertEqual(timeout, 123)
        self.assertEqual(args[args.index("--user") + 1], "Player Name")
        self.assertEqual(args[args.index("--type") + 1], "osr")


if __name__ == "__main__":
    unittest.main()
