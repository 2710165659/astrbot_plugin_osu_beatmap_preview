import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from PIL import Image

from service.errors import ManiaMapAnalyserError
from service.image_bid_recognizer import ImageBidRecognizer, consensus, parse_bid
from service.preview_request import COMMAND_TO_FMT, parse_request


class ReplyRequestTests(unittest.TestCase):
    def test_all_preview_commands_accept_missing_bid(self):
        for command, fmt in COMMAND_TO_FMT.items():
            with self.subTest(command=command):
                request = parse_request(command, "", allow_missing_bid=True)
                self.assertIsNone(request.bid)
                self.assertEqual(request.fmt, fmt)
        video = parse_request("vv", "", allow_missing_bid=True)
        self.assertEqual(video.time_points, ("preview",))
        self.assertEqual(video.duration_time, 30.0)

    def test_reply_options_match_explicit_bid_options(self):
        for command, tail in (
            ("v", "+hd+hr --no-cache"),
            ("vg", "+dt t=10+30"),
            ("vv", "--full --bg"),
            ("vv", "t=30+60"),
            ("vp", ":3 +4k t=30+60"),
            ("vgcl", ":m ht0.8 t=-2+10"),
        ):
            with self.subTest(command=command, tail=tail):
                reply = parse_request(command, tail, allow_missing_bid=True)
                self.assertIsNone(reply.bid)
                if tail.startswith(":"):
                    convert, options = tail.split(maxsplit=1)
                    explicit_tail = f"{convert} 5170433 {options}"
                else:
                    explicit_tail = f"5170433 {tail}"
                explicit = parse_request(command, explicit_tail)
                self.assertEqual(
                    {key: value for key, value in vars(reply).items() if key != "bid"},
                    {key: value for key, value in vars(explicit).items() if key != "bid"},
                )

    def test_explicit_bid_has_priority(self):
        for command in COMMAND_TO_FMT:
            with self.subTest(command=command):
                self.assertEqual(
                    parse_request(command, "5170433+dt", allow_missing_bid=True),
                    parse_request(command, "5170433+dt"),
                )

    def test_no_reply_keeps_existing_parsing(self):
        self.assertIsNone(parse_request("v", "").bid)
        with self.assertRaises(ValueError):
            parse_request("vg", "+dt")


class ImageBidTests(unittest.TestCase):
    def test_consensus_requires_matching_confident_digits(self):
        self.assertEqual(consensus([("b5170433", .95), ("5170433", .99)], .9), "5170433")
        for results in (
            [("5170433", .99)],
            [("5170433", .99), ("5170434", .99)],
            [("5170433", .89), ("5170433", .99)],
            [("517O433", .99), ("517O433", .99)],
        ):
            with self.subTest(results=results), self.assertRaises(ManiaMapAnalyserError):
                consensus(results, .9)
        for text in ("1234", "012345", "12345678901", "bID5170433"):
            self.assertIsNone(parse_bid(text))

    def test_recognize_uses_two_preprocessed_images(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "card.png"
            Image.new("RGB", (1920, 1080)).save(path)
            recognizer = ImageBidRecognizer()
            recognizer._engine = Mock(return_value=([("b5170433", .95), ("5170433", .99)], .01))
            self.assertEqual(recognizer.recognize(str(path)), "5170433")
            images = recognizer._engine.call_args.args[0]
            self.assertEqual(len(images), 2)
            self.assertEqual(images[0].shape, images[1].shape)
            self.assertEqual(images[0].shape[2], 3)

    def test_rejects_non_card_images_and_busy_recognizer(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cropped.png"
            Image.new("RGB", (640, 640)).save(path)
            with self.assertRaises(ManiaMapAnalyserError):
                ImageBidRecognizer.prepare(str(path))
        recognizer = ImageBidRecognizer()
        recognizer._lock.acquire()
        try:
            with self.assertRaisesRegex(ManiaMapAnalyserError, "正在进行"):
                recognizer.recognize("unused.png")
        finally:
            recognizer._lock.release()


if __name__ == "__main__":
    unittest.main()
