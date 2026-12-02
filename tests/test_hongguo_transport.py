# -*- coding: utf-8 -*-
"""Offline HTTP transport regression tests using ordinary synthetic byte ranges."""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

source = Path(__file__).resolve().parents[1] / "py" / "红果短剧.py"
spec = importlib.util.spec_from_file_location("hongguo_transport_test", source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.spider = module.Spider()
        self.stream = {"url": "https://example.invalid/video.mp4", "ua": "test"}

    def test_connection_timeout_preserves_read_timeout_and_reuses_session(self):
        session = Mock()
        session.request.return_value.status_code = 200
        with patch.object(module.requests, "Session", return_value=session) as factory:
            self.spider._http("GET", self.stream["url"], timeout=15)
            self.spider._http("POST", self.stream["url"], timeout=4)
        factory.assert_called_once()
        self.assertEqual(session.request.call_args_list[0].kwargs["timeout"], (4.0, 15))
        self.assertEqual(session.request.call_args_list[1].kwargs["timeout"], (4.0, 4))
        self.assertEqual(session.cookies.clear.call_count, 4)

    def test_prefix_hit_needs_no_network(self):
        self.spider._initial_range = (self.stream, b"abcdefgh")
        with patch.object(self.spider, "_read_media_range") as fetch:
            self.assertEqual(self.spider._read_with_initial_range(self.stream, 2, 5, 20), b"cdef")
        fetch.assert_not_called()

    def test_partial_hit_fetches_only_missing_bytes(self):
        self.spider._initial_range = (self.stream, b"abcdefgh")
        with patch.object(self.spider, "_read_media_range", return_value=(b"ijkl", 20)) as fetch:
            self.assertEqual(self.spider._read_with_initial_range(self.stream, 5, 11, 20), b"fghijkl")
        fetch.assert_called_once_with(self.stream, 8, 11, 20)

    def test_prefix_is_not_reused_for_another_stream(self):
        self.spider._initial_range = (self.stream, b"abcdefgh")
        other = dict(self.stream)
        with patch.object(self.spider, "_read_media_range", return_value=(b"new", 20)) as fetch:
            self.assertEqual(self.spider._read_with_initial_range(other, 0, 2, 20), b"new")
        fetch.assert_called_once_with(other, 0, 2, 20)

    def response(self, status, headers, chunks):
        response = Mock(status_code=status, headers=headers)
        response.iter_content.return_value = iter(chunks)
        manager = Mock()
        manager.__enter__ = Mock(return_value=response)
        manager.__exit__ = Mock(return_value=False)
        return manager, response

    def test_range_validation_and_short_final_range(self):
        manager, _ = self.response(206, {"Content-Range": "bytes 8-9/10"}, [b"ij"])
        with patch.object(self.spider, "_http", return_value=manager):
            self.assertEqual(self.spider._read_media_range(self.stream, 8, 15, 4), (b"ij", 10))
        manager, _ = self.response(206, {"Content-Range": "bytes 0-1/10"}, [b"ab"])
        with patch.object(self.spider, "_http", return_value=manager):
            with self.assertRaises(ValueError):
                self.spider._read_media_range(self.stream, 8, 9, 4)

    def test_range_ignored_at_zero_does_not_read_entire_body(self):
        def chunks():
            yield b"abcdefgh"
            raise AssertionError("must not consume remaining video")
        manager, response = self.response(200, {"Content-Length": "100"}, chunks())
        with patch.object(self.spider, "_http", return_value=manager) as request:
            self.assertEqual(self.spider._read_media_range(self.stream, 0, 3, 4), (b"abcd", 100))
        self.assertTrue(request.call_args.kwargs["stream"])
        response.iter_content.assert_called_once()

    def test_rejects_truncated_range(self):
        manager, _ = self.response(206, {"Content-Range": "bytes 0-3/10"}, [b"ab"])
        with patch.object(self.spider, "_http", return_value=manager):
            with self.assertRaises(ValueError):
                self.spider._read_media_range(self.stream, 0, 3, 4)


    def test_expired_budget_does_not_start_http(self):
        self.spider._http_local.deadline = 9.0
        with patch.object(module.time, "monotonic", return_value=10.0), \
             patch.object(module.requests, "Session") as factory:
            with self.assertRaises(TimeoutError):
                self.spider._http("GET", self.stream["url"], timeout=15)
        factory.assert_not_called()

    def test_budget_clamps_connect_and_read(self):
        session = Mock()
        self.spider._http_local.deadline = 12.0
        with patch.object(module.time, "monotonic", return_value=10.0), \
             patch.object(module.requests, "Session", return_value=session):
            self.spider._http("GET", self.stream["url"], timeout=15)
        self.assertEqual(session.request.call_args.kwargs["timeout"], (0.5, 1.5))

    def test_budget_is_restored_after_failure(self):
        def operation():
            self.assertIsNotNone(self.spider._http_local.deadline)
            raise RuntimeError("test")
        with self.assertRaises(RuntimeError):
            self.spider._with_http_budget(25, operation)
        self.assertIsNone(self.spider._http_local.deadline)

    def test_suffix_ranges_use_length_not_end_offset(self):
        self.assertEqual(self.spider._requested_range("bytes=-100", 1000), (900, 999))
        self.assertEqual(self.spider._requested_range("bytes=-2000", 1000), (0, 999))
        self.assertEqual(self.spider._requested_range("bytes=900-", 1000), (900, 999))
        self.assertEqual(self.spider._requested_range("bytes=1000-", 1000), (1000, 999))
        self.assertEqual(self.spider._requested_range("bytes=-0", 1000), (1000, 999))
        self.assertEqual(self.spider._requested_range("bytes=0-1,4-5", 1000), (1000, 999))


if __name__ == "__main__":
    unittest.main()
