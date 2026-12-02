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


    def test_public_cache_only_honors_explicit_freshness(self):
        age = self.spider._public_cache_age
        self.assertEqual(age({"Cache-Control": "public, max-age=120", "Age": "10"}), 30)
        self.assertEqual(age({"Cache-Control": "public, max-age=20", "Age": "5"}), 15)
        for headers in ({}, {"Cache-Control": "private, max-age=30"},
                        {"Cache-Control": "public, no-store, max-age=30"},
                        {"Cache-Control": "public, max-age=30", "Age": "31"},
                        {"Cache-Control": "public, max-age=30", "Set-Cookie": "a=b"}):
            self.assertEqual(age(headers), 0)

    def test_public_cache_expiry_and_copy_isolation(self):
        headers = {"Cache-Control": "public, max-age=20"}
        with patch.object(module.time, "monotonic", return_value=10):
            self.spider._remember_public("a", {"rows": [1]}, headers)
            cached = self.spider._public_cached("a")
            cached["rows"].append(2)
            self.assertEqual(self.spider._public_cached("a"), {"rows": [1]})
        with patch.object(module.time, "monotonic", return_value=30):
            self.assertIsNone(self.spider._public_cached("a"))

    def test_public_cache_is_bounded(self):
        headers = {"Cache-Control": "public, max-age=20"}
        for index in range(module.PUBLIC_CACHE_LIMIT + 1):
            self.spider._remember_public(str(index), {"row": index}, headers)
        self.assertIsNone(self.spider._public_cached("0"))
        self.assertEqual(len(self.spider._public_cache), module.PUBLIC_CACHE_LIMIT)

    def test_catalog_cache_does_not_retain_detail_or_player_pages(self):
        response = Mock(text='_ROUTER_DATA = {"loaderData":{"test":1}}',
                        headers={"Cache-Control": "public, max-age=30"})
        with patch.object(self.spider, "_http", return_value=response) as request:
            for path in ("/category?tab=1", "/detail?series_id=1", "/player/1"):
                url = module.SITE + path
                self.spider._router_data(url)
                self.spider._router_data(url)
        self.assertEqual(request.call_count, 5)

    def test_large_suffix_starts_at_requested_offset(self):
        total = module.SEG_SIZE * 5
        start, end = self.spider._requested_range("bytes=-" + str(module.SEG_SIZE * 2), total)
        self.assertEqual(start, module.SEG_SIZE * 3)
        self.assertEqual(end - start + 1, module.SEG_SIZE)


    def test_initial_read_combines_zero_based_ranges(self):
        size = self.spider._initial_read_size
        self.assertEqual(size(""), module.STARTUP_SEG_SIZE)
        self.assertEqual(size("bytes=0-"), module.STARTUP_SEG_SIZE)
        self.assertEqual(size("bytes=0-524287"), 524288)
        self.assertEqual(size("bytes=0-1"), module.INITIAL_RANGE_SIZE)
        self.assertEqual(size("bytes=0-99999999"), module.SEG_SIZE)
        self.assertEqual(size("bytes=100-"), module.INITIAL_RANGE_SIZE)
        self.assertEqual(size("bytes=-100"), module.INITIAL_RANGE_SIZE)

    def test_combined_initial_read_can_serve_first_segment_without_second_fetch(self):
        self.spider._initial_range = (self.stream, b"x" * module.SEG_SIZE)
        with patch.object(self.spider, "_read_media_range") as fetch:
            data = self.spider._read_with_initial_range(self.stream, 0, module.SEG_SIZE - 1, module.SEG_SIZE * 2)
        self.assertEqual(len(data), module.SEG_SIZE)
        fetch.assert_not_called()

    def test_operation_reports_request_count_and_restores_scope(self):
        session = Mock()
        session.request.return_value.status_code = 200
        def operation():
            self.spider._http("GET", self.stream["url"], timeout=4)
            self.spider._http("GET", self.stream["url"], timeout=4)
            self.assertEqual(self.spider._http_local.request_count, 2)
        with patch.object(module.requests, "Session", return_value=session):
            self.spider._with_http_budget(25, operation)
        self.assertIsNone(self.spider._http_local.request_count)


    def test_segment_size_only_grows_when_data_is_ready(self):
        p = self.spider
        self.assertEqual(p._segment_limit(self.stream, "bytes=0-", True), module.STARTUP_SEG_SIZE)
        self.assertEqual(p._segment_limit(self.stream, "bytes=0-999999", True), module.SEG_SIZE)
        self.assertEqual(p._segment_limit(self.stream, "bytes=524288-", False), module.SEG_SIZE)
        p._ahead_range = (self.stream, 524288, b"x" * module.WARM_SEG_SIZE,
                          module.time.monotonic() + 20)
        self.assertEqual(p._segment_limit(self.stream, "bytes=524288-", False), module.WARM_SEG_SIZE)
        self.assertEqual(p._segment_limit(self.stream, "bytes=524288-524300", False), module.SEG_SIZE)
        self.assertEqual(p._requested_range("bytes=0-", module.SEG_SIZE * 5, module.STARTUP_SEG_SIZE),
                         (0, module.STARTUP_SEG_SIZE - 1))

    def test_ahead_hit_and_partial_hit_preserve_exact_offsets(self):
        p = self.spider
        p._ahead_range = (self.stream, 4, b"efgh", module.time.monotonic() + 20)
        with patch.object(p, "_read_media_range", return_value=(b"ij", 20)) as fetch:
            self.assertEqual(p._read_with_initial_range(self.stream, 5, 7, 20), b"fgh")
            fetch.assert_not_called()
            self.assertEqual(p._read_with_initial_range(self.stream, 6, 9, 20), b"ghij")
            fetch.assert_called_once_with(self.stream, 8, 9, 20)

    def test_expired_ahead_does_not_serve_bytes(self):
        p = self.spider
        p._ahead_range = (self.stream, 4, b"efgh", module.time.monotonic() - 1)
        with patch.object(p, "_read_media_range", return_value=(b"xy", 20)) as fetch:
            self.assertEqual(p._read_with_initial_range(self.stream, 4, 5, 20), b"xy")
            fetch.assert_called_once_with(self.stream, 4, 5, 20)
        self.assertIsNone(p._ahead_range)

    def test_read_ahead_is_bounded_and_cancelled_on_switch(self):
        p = self.spider
        generation = p._activate_media_cache(self.stream)
        total = module.SEG_SIZE * 12
        with patch.object(p, "_read_media_range",
                          side_effect=lambda stream, start, end, timeout: (b"x" * (end - start + 1), total)) as fetch:
            p._fill_ahead(self.stream, generation, module.SEG_SIZE, total)
            self.assertEqual(fetch.call_count, 4)
            self.assertEqual(len(p._ahead_range[2]), module.READ_AHEAD_SIZE)
            p._activate_media_cache(dict(self.stream))
            self.assertIsNone(p._ahead_range)
            p._fill_ahead(self.stream, generation, module.SEG_SIZE, total)
            self.assertEqual(fetch.call_count, 4)

    def test_seek_invalidates_old_window_and_does_not_start_speculation(self):
        p = self.spider
        generation = p._activate_media_cache(self.stream)
        p._last_media_end = module.SEG_SIZE - 1
        p._ahead_range = (self.stream, module.SEG_SIZE, b"x" * module.SEG_SIZE,
                          module.time.monotonic() + 20)
        with patch.object(module.threading, "Thread") as worker:
            p._note_media_read(self.stream, generation, 5 * module.SEG_SIZE,
                               6 * module.SEG_SIZE - 1, 10 * module.SEG_SIZE)
        worker.assert_not_called()
        self.assertIsNone(p._ahead_range)
        self.assertNotEqual(p._cache_generation, generation)

    def test_first_small_probe_does_not_start_speculation(self):
        p = self.spider
        generation = p._activate_media_cache(self.stream)
        with patch.object(module.threading, "Thread") as worker:
            p._note_media_read(self.stream, generation, 0, 1, module.SEG_SIZE * 5)
        worker.assert_not_called()


    def test_first_large_read_does_not_launch_background_worker(self):
        p = self.spider
        generation = p._activate_media_cache(self.stream)
        with patch.object(module.threading, "Thread") as worker:
            p._note_media_read(self.stream, generation, 0, module.STARTUP_SEG_SIZE - 1, module.SEG_SIZE * 8)
            worker.assert_not_called()
            p._note_media_read(self.stream, generation, module.STARTUP_SEG_SIZE,
                               module.STARTUP_SEG_SIZE + module.SEG_SIZE - 1, module.SEG_SIZE * 8)
            worker.assert_called_once()

    def test_speculation_stops_when_foreground_is_busy(self):
        p = self.spider
        generation = p._activate_media_cache(self.stream)
        p._foreground_reads = 1
        with patch.object(p, "_read_media_range") as fetch:
            p._fill_ahead(self.stream, generation, module.SEG_SIZE, module.SEG_SIZE * 8)
        fetch.assert_not_called()

    def test_player_logs_direct_route_without_logging_url(self):
        p = self.spider
        with patch.object(p, "_player_content", return_value={"parse": 0, "url": "https://example.invalid/secret"}):
            # A mock does not have the function name used in the production timing wrapper.
            p._player_content.__name__ = "_player_content"
            with self.assertLogs("hongguo.playback", level="WARNING") as logs:
                p.playerContent("", "123")
        combined = " ".join(logs.output)
        self.assertIn("route=direct", combined)
        self.assertIn("perf_revision=", combined)
        self.assertNotIn("secret", combined)


    def test_idle_connection_pool_is_replaced(self):
        first, second = Mock(), Mock()
        p = self.spider
        with patch.object(module.requests, "Session", side_effect=[first, second]) as factory:
            with patch.object(module.time, "monotonic", return_value=100.0):
                p._http("GET", self.stream["url"], timeout=4)
            with patch.object(module.time, "monotonic", return_value=146.0):
                p._http("GET", self.stream["url"], timeout=4)
        self.assertEqual(factory.call_count, 2)
        first.close.assert_called_once()
        second.request.assert_called_once()

    def test_connection_failure_does_not_replay_and_next_call_replaces_pool(self):
        first, second = Mock(), Mock()
        first.request.side_effect = module.requests.exceptions.ConnectionError("test")
        with patch.object(module.requests, "Session", side_effect=[first, second]) as factory:
            with self.assertRaises(module.requests.exceptions.ConnectionError):
                self.spider._http("GET", self.stream["url"], timeout=4)
            first.request.assert_called_once()
            first.close.assert_called_once()
            self.assertIsNone(self.spider._http_local.session)
            self.spider._http("GET", self.stream["url"], timeout=4)
        self.assertEqual(factory.call_count, 2)
        second.request.assert_called_once()

    def test_deadline_guard(self):
        p = self.spider
        self.assertFalse(p._http_budget_exhausted())
        p._http_local.deadline = 10.0
        with patch.object(module.time, "monotonic", return_value=9.0):
            self.assertFalse(p._http_budget_exhausted())
        with patch.object(module.time, "monotonic", return_value=10.0):
            self.assertTrue(p._http_budget_exhausted())

    def test_latency_percentiles_and_sample_limit(self):
        p = self.spider
        with self.assertLogs("hongguo.playback", level="WARNING"):
            for number in range(1, 41):
                result = p._record_latency("test", number * 100)
            self.assertEqual(result, (40, 2000, 3800))
            result = p._record_latency("test", 10000)
        self.assertEqual(result[0], module.PERF_SAMPLE_LIMIT)
        self.assertNotIn(100, p._perf_samples["test"])


if __name__ == "__main__":
    unittest.main()
