"""Tests for the AWNET HTTP service."""

import io
import json
import logging
import runpy
from http import HTTPStatus
from pathlib import Path
from socketserver import ThreadingMixIn
from unittest.mock import Mock
from wsgiref import simple_server
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer

import pytest
import requests
from rootfs import awnet

AWNET_PATH = Path(__file__).parents[1] / "rootfs" / "awnet.py"


@pytest.fixture
def reset_config(monkeypatch):
    """Restore mutable module settings for each test."""
    monkeypatch.setattr(awnet, "PASSKEY_OVERRIDE", "")
    monkeypatch.setattr(awnet, "SUPERVISOR_TOKEN", None)
    monkeypatch.setattr(awnet, "HA_API_AUTH_TOKEN", "test-token")
    monkeypatch.setattr(awnet, "HA_API_BASE_URL", "http://homeassistant/api/")
    monkeypatch.setattr(awnet, "HA_API_VALIDATE_CERTIFICATE", True)
    monkeypatch.setattr(awnet, "HA_API_TIMEOUT", 10)
    return awnet


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("AA:BB:CC:DD:EE:FF", "aa:bb:cc:dd:ee:ff"),
        ("AABBCCDDEEFF", "aa:bb:cc:dd:ee:ff"),
        ("AA-BB-CC-DD-EE-FF", "aa:bb:cc:dd:ee:ff"),
        ("AABB.CCDD.EEFF", "aa:bb:cc:dd:ee:ff"),
        ("not-a-mac", "not-a-mac"),
    ],
)
def test_format_mac(value, expected):
    assert awnet.format_mac(value) == expected


def test_get_headers_includes_http_and_content_type():
    headers = awnet.get_headers(
        {
            "HTTP_USER_AGENT": "weather-station",
            "HTTP_X_DEVICE_ID": "station-1",
            "CONTENT_TYPE": "application/json",
            "QUERY_STRING": "ignored",
        }
    )

    assert dict(headers.items()) == {
        "USER-AGENT": "weather-station",
        "X-DEVICE-ID": "station-1",
        "CONTENT-TYPE": "application/json",
    }


def test_get_headers_without_content_type():
    assert dict(
        awnet.get_headers(
            {"PATH_INFO": "/", "HTTP_USER_AGENT": "weather-station"}
        ).items()
    ) == {"USER-AGENT": "weather-station"}


def test_send_discovery_skips_when_supervisor_token_is_missing(
    reset_config, monkeypatch
):
    post = Mock()
    monkeypatch.setattr(awnet.requests, "post", post)

    reset_config.send_discovery("AABBCCDDEEFF")

    post.assert_not_called()


@pytest.mark.parametrize("status_code", [HTTPStatus.OK, HTTPStatus.SERVICE_UNAVAILABLE])
def test_send_discovery_posts_discovery_payload(reset_config, monkeypatch, status_code):
    reset_config.SUPERVISOR_TOKEN = "supervisor-token"
    response = Mock(status_code=status_code, content=b"response")
    post = Mock(return_value=response)
    monkeypatch.setattr(awnet.requests, "post", post)

    reset_config.send_discovery("AABBCCDDEEFF")

    args, kwargs = post.call_args
    assert args == ("http://supervisor/discovery",)
    assert kwargs["headers"]["Authorization"] == "Bearer supervisor-token"
    assert kwargs["verify"] is True
    assert kwargs["timeout"] == 10
    data = json.loads(kwargs["data"])
    assert isinstance(data, dict)
    assert data == {
        "service": "awnet_local",
        "config": {
            awnet.CONF_MAC: "aa:bb:cc:dd:ee:ff",
            awnet.CONF_NAME: "Weather Station aa:bb:cc:dd:ee:ff",
        },
    }


def test_send_discovery_logs_request_exception(reset_config, monkeypatch, caplog):
    reset_config.SUPERVISOR_TOKEN = "supervisor-token"
    monkeypatch.setattr(
        awnet.requests,
        "post",
        Mock(side_effect=requests.exceptions.ConnectionError),
    )

    with caplog.at_level(logging.ERROR):
        reset_config.send_discovery("AABBCCDDEEFF")

    assert "Failed to send data to HA Supervisor" in caplog.text


@pytest.mark.parametrize(
    ("return_response", "expected_url"),
    [
        (True, "http://homeassistant/api/services/awnet_local/update?return_response"),
        (False, "http://homeassistant/api/services/awnet_local/update"),
    ],
)
def test_publish_posts_update(reset_config, monkeypatch, return_response, expected_url):
    response = Mock(status_code=HTTPStatus.OK, content=b"ok")
    post = Mock(return_value=response)
    monkeypatch.setattr(awnet.requests, "post", post)
    payload = {"PASSKEY": "AA:BB:CC:DD:EE:FF", "tempf": "70"}

    reset_config.publish(payload, return_response=return_response)

    args, kwargs = post.call_args
    assert args == (expected_url,)
    assert kwargs["data"] == '{"PASSKEY": "AA:BB:CC:DD:EE:FF", "tempf": "70"}'
    assert kwargs["headers"]["Authorization"] == "Bearer test-token"
    assert kwargs["verify"] is True
    assert kwargs["timeout"] == 10


def test_publish_logs_request_exception(reset_config, monkeypatch, caplog):
    monkeypatch.setattr(
        awnet.requests,
        "post",
        Mock(side_effect=requests.exceptions.ConnectionError),
    )

    with caplog.at_level(logging.WARNING):
        reset_config.publish({"PASSKEY": "station"})

    assert "This update was dropped." in caplog.text


def test_publish_retries_without_return_response_for_old_service(
    reset_config, monkeypatch, caplog
):
    old_response = Mock(status_code=HTTPStatus.BAD_REQUEST, content=b"old service")
    old_response.json.return_value = {
        "message": "Service does not support responses. Remove return_response"
        " from request."
    }
    success_response = Mock(status_code=HTTPStatus.OK, content=b"ok")
    post = Mock(side_effect=[old_response, success_response])
    monkeypatch.setattr(awnet.requests, "post", post)

    with caplog.at_level(logging.WARNING):
        reset_config.publish({"PASSKEY": "station"})

    assert post.call_count == 2
    assert post.call_args_list[0].args == (
        "http://homeassistant/api/services/awnet_local/update?return_response",
    )
    assert post.call_args_list[1].args == (
        "http://homeassistant/api/services/awnet_local/update",
    )
    assert "retrying without" in caplog.text


def test_publish_bad_request_with_invalid_json_sends_discovery(
    reset_config, monkeypatch, caplog
):
    response = Mock(status_code=HTTPStatus.BAD_REQUEST, content=b"invalid")
    response.json.side_effect = requests.exceptions.JSONDecodeError("bad", "", 0)
    post = Mock(return_value=response)
    discovery = Mock()
    monkeypatch.setattr(awnet.requests, "post", post)
    monkeypatch.setattr(awnet, "send_discovery", discovery)

    with caplog.at_level(logging.WARNING):
        reset_config.publish({"PASSKEY": "station"})

    discovery.assert_called_once_with("station")
    assert "not valid JSON" in caplog.text


def test_publish_bad_request_without_compatibility_message_sends_discovery(
    reset_config, monkeypatch
):
    response = Mock(status_code=HTTPStatus.BAD_REQUEST, content=b"bad request")
    response.json.return_value = {"message": "Invalid station"}
    monkeypatch.setattr(awnet.requests, "post", Mock(return_value=response))
    discovery = Mock()
    monkeypatch.setattr(awnet, "send_discovery", discovery)

    reset_config.publish({"PASSKEY": "station"})

    discovery.assert_called_once_with("station")


@pytest.mark.parametrize(
    ("status_code", "expected_log"),
    [
        (HTTPStatus.BAD_GATEWAY, "may not be available"),
        (HTTPStatus.INTERNAL_SERVER_ERROR, "unknown error"),
    ],
)
def test_publish_logs_other_http_errors(
    reset_config, monkeypatch, caplog, status_code, expected_log
):
    response = Mock(status_code=status_code, content=b"error")
    monkeypatch.setattr(awnet.requests, "post", Mock(return_value=response))

    with caplog.at_level(logging.WARNING):
        reset_config.publish({"PASSKEY": "station"})

    assert expected_log in caplog.text


@pytest.mark.parametrize("status_code", [HTTPStatus.OK, HTTPStatus.CREATED])
def test_publish_accepts_success_statuses(reset_config, monkeypatch, status_code):
    response = Mock(status_code=status_code, content=b"ok")
    monkeypatch.setattr(awnet.requests, "post", Mock(return_value=response))

    reset_config.publish({"PASSKEY": "station"})


def test_publish_sends_supervisor_discovery_when_requested(reset_config, monkeypatch):
    reset_config.SUPERVISOR_TOKEN = "supervisor-token"
    response = Mock(status_code=HTTPStatus.OK, content=b"ok")
    response.json.return_value = {
        "service_response": {
            "discovery_needed": True,
            "discovery_mac": "aa:bb:cc:dd:ee:ff",
        }
    }
    monkeypatch.setattr(awnet.requests, "post", Mock(return_value=response))
    discovery = Mock()
    monkeypatch.setattr(awnet, "send_discovery", discovery)

    reset_config.publish({"PASSKEY": "station"})

    discovery.assert_called_once_with("aa:bb:cc:dd:ee:ff")


def test_publish_supervisor_response_without_discovery_does_not_notify(
    reset_config, monkeypatch
):
    reset_config.SUPERVISOR_TOKEN = "supervisor-token"
    response = Mock(status_code=HTTPStatus.OK, content=b"ok")
    response.json.return_value = {"service_response": {"discovery_needed": False}}
    monkeypatch.setattr(awnet.requests, "post", Mock(return_value=response))
    discovery = Mock()
    monkeypatch.setattr(awnet, "send_discovery", discovery)

    reset_config.publish({"PASSKEY": "station"})

    discovery.assert_not_called()


def test_publish_logs_invalid_supervisor_response(reset_config, monkeypatch, caplog):
    reset_config.SUPERVISOR_TOKEN = "supervisor-token"
    response = Mock(status_code=HTTPStatus.OK, content=b"invalid")
    response.json.side_effect = requests.exceptions.JSONDecodeError("bad", "", 0)
    monkeypatch.setattr(awnet.requests, "post", Mock(return_value=response))

    with caplog.at_level(logging.WARNING):
        reset_config.publish({"PASSKEY": "station"})

    assert "not valid JSON" in caplog.text


@pytest.mark.parametrize(
    ("override", "expected_passkey"),
    [
        ("", "AABBCCDDEEFF"),
        ("not-a-mac", "AABBCCDDEEFF"),
        ("11:22:33:44:55:66", "11:22:33:44:55:66"),
    ],
)
def test_handle_results_normalizes_values_and_optional_passkey_override(
    reset_config, monkeypatch, override, expected_passkey
):
    reset_config.PASSKEY_OVERRIDE = override
    publish = Mock()
    monkeypatch.setattr(awnet, "publish", publish)
    result = {"PASSKEY": ["AABBCCDDEEFF"], "tempf": ["70"]}

    reset_config.handle_results(result)

    assert result == {"PASSKEY": expected_passkey, "tempf": "70"}
    publish.assert_called_once_with(result)


def test_handle_results_logs_values_with_multiple_items(
    reset_config, monkeypatch, caplog
):
    publish = Mock()
    monkeypatch.setattr(awnet, "publish", publish)
    result = {"PASSKEY": ["station"], "tempf": ["70", "71"]}

    with caplog.at_level(logging.ERROR):
        reset_config.handle_results(result)

    assert result["tempf"] == ["70", "71"]
    assert "Unexpected list size for key tempf" in caplog.text
    publish.assert_called_once_with(result)


def test_application_returns_bad_request_when_query_is_missing(reset_config):
    start_response = Mock()

    response = reset_config.application({"QUERY_STRING": ""}, start_response)

    start_response.assert_called_once_with(
        "400 Bad Request", [("Content-Type", "text/plain")]
    )
    assert response == [b"Missing query string"]


def test_application_processes_query_and_returns_ok(reset_config, monkeypatch):
    handle_results = Mock()
    monkeypatch.setattr(awnet, "handle_results", handle_results)
    start_response = Mock()

    response = reset_config.application(
        {"QUERY_STRING": "PASSKEY=station&tempf=70"}, start_response
    )

    start_response.assert_called_once_with("200 OK", [("Content-Type", "text/plain")])
    handle_results.assert_called_once_with({"PASSKEY": ["station"], "tempf": ["70"]})
    assert response == [b""]


def test_request_handler_swallows_connection_timeout(monkeypatch, caplog):
    handler = object.__new__(awnet.AWNETWSGIRequestHandler)
    handler.client_address = ("192.0.2.10", 1234)
    monkeypatch.setattr(WSGIRequestHandler, "handle", Mock(side_effect=TimeoutError))

    with caplog.at_level(logging.WARNING):
        handler.handle()

    assert "Timed out waiting" in caplog.text


def test_request_handler_delegates_normal_connection(monkeypatch):
    handler = object.__new__(awnet.AWNETWSGIRequestHandler)
    parent_handle = Mock()
    monkeypatch.setattr(WSGIRequestHandler, "handle", parent_handle)

    handler.handle()

    parent_handle.assert_called_once_with()


def make_request_handler(requestline, extra_lines=b""):
    handler = object.__new__(awnet.AWNETWSGIRequestHandler)
    handler.raw_requestline = requestline
    handler.rfile = io.BytesIO(extra_lines)
    handler.send_error = Mock()
    return handler


def test_parse_request_uses_well_formed_requestline(monkeypatch):
    handler = make_request_handler(b"GET / HTTP/1.1\r\n")
    parent_parse = Mock(return_value=True)
    monkeypatch.setattr(WSGIRequestHandler, "parse_request", parent_parse)

    assert handler.parse_request() is True

    parent_parse.assert_called_once_with()
    assert handler.raw_requestline == b"GET / HTTP/1.1\r\n"


def test_parse_request_appends_noncompliant_extra_line(monkeypatch):
    handler = make_request_handler(b"GET /?PASSKEY=station", b" HTTP/1.1\r\n")
    parent_parse = Mock(return_value=True)
    monkeypatch.setattr(WSGIRequestHandler, "parse_request", parent_parse)

    assert handler.parse_request() is True

    assert handler.raw_requestline == b"GET /?PASSKEY=station HTTP/1.1"
    parent_parse.assert_called_once_with()


def test_parse_request_stops_reading_after_configured_limit(monkeypatch, caplog):
    handler = make_request_handler(b"broken", b"one\ntwo\nthree\n")
    parent_parse = Mock(return_value=False)
    monkeypatch.setattr(WSGIRequestHandler, "parse_request", parent_parse)

    with caplog.at_level(logging.WARNING):
        assert handler.parse_request() is False

    assert "still not detected properly" in caplog.text
    parent_parse.assert_called_once_with()


@pytest.mark.parametrize(
    ("requestline", "extra_lines"),
    [
        (
            b"broken",
            b"x" * (awnet.MAX_REQUEST_LINE_LENGTH + 1),
        ),
        (
            b"x" * awnet.MAX_REQUEST_LINE_LENGTH,
            b"y HTTP/1.1\n",
        ),
    ],
)
def test_parse_request_rejects_oversized_requestline(requestline, extra_lines):
    handler = make_request_handler(requestline, extra_lines)

    assert handler.parse_request() is False

    handler.send_error.assert_called_once_with(HTTPStatus.URI_TOO_LONG)
    assert handler.requestline == ""
    assert handler.request_version == ""
    assert handler.command == ""


def test_log_message_uses_module_logger(monkeypatch):
    handler = object.__new__(awnet.AWNETWSGIRequestHandler)
    logger = Mock()
    monkeypatch.setattr(awnet, "_LOGGER", logger)

    handler.log_message("request %s", "ok")

    logger.info.assert_called_once_with("request %s", "ok")


def test_threading_server_initializes_bounded_request_slots(monkeypatch):
    server = object.__new__(awnet.ThreadingWSGIServer)
    parent_init = Mock()
    monkeypatch.setattr(WSGIServer, "__init__", parent_init)

    server.__init__(("localhost", 0), awnet.application)

    parent_init.assert_called_once_with(("localhost", 0), awnet.application)
    acquired_slots = [
        server._request_slots.acquire(blocking=False) for _ in range(awnet.MAX_THREADS)
    ]
    assert all(acquired_slots)
    assert server._request_slots.acquire(blocking=False) is False
    for _ in acquired_slots:
        server._request_slots.release()


def test_threading_server_drops_request_when_all_slots_are_busy(monkeypatch):
    monkeypatch.setattr(awnet, "MAX_THREADS", 2)
    server = object.__new__(awnet.ThreadingWSGIServer)
    monkeypatch.setattr(WSGIServer, "__init__", Mock())
    server.__init__(("localhost", 0), awnet.application)
    for _ in range(awnet.MAX_THREADS):
        assert server._request_slots.acquire(blocking=False)
    shutdown = Mock()
    monkeypatch.setattr(WSGIServer, "shutdown_request", shutdown)

    server.process_request("request", ("192.0.2.10", 1234))

    shutdown.assert_called_once_with("request")
    assert server._request_slots.acquire(blocking=False) is False
    for _ in range(awnet.MAX_THREADS):
        server._request_slots.release()


def test_threading_server_releases_slot_if_thread_cannot_start(monkeypatch):
    monkeypatch.setattr(awnet, "MAX_THREADS", 2)
    server = object.__new__(awnet.ThreadingWSGIServer)
    monkeypatch.setattr(WSGIServer, "__init__", Mock())
    server.__init__(("localhost", 0), awnet.application)
    monkeypatch.setattr(
        ThreadingMixIn,
        "process_request",
        Mock(side_effect=RuntimeError("thread failed")),
    )

    with pytest.raises(RuntimeError, match="thread failed"):
        server.process_request("request", ("192.0.2.10", 1234))

    acquired_slots = [
        server._request_slots.acquire(blocking=False) for _ in range(awnet.MAX_THREADS)
    ]
    assert all(acquired_slots)
    for _ in acquired_slots:
        server._request_slots.release()


def test_threading_server_releases_slot_after_request_thread(monkeypatch):
    monkeypatch.setattr(awnet, "MAX_THREADS", 2)
    server = object.__new__(awnet.ThreadingWSGIServer)
    monkeypatch.setattr(WSGIServer, "__init__", Mock())
    server.__init__(("localhost", 0), awnet.application)
    server._request_slots.acquire()
    parent_process = Mock(side_effect=RuntimeError("request failed"))
    monkeypatch.setattr(ThreadingMixIn, "process_request_thread", parent_process)

    with pytest.raises(RuntimeError, match="request failed"):
        server.process_request_thread("request", ("192.0.2.10", 1234))

    parent_process.assert_called_once_with("request", ("192.0.2.10", 1234))
    acquired_slots = [
        server._request_slots.acquire(blocking=False) for _ in range(awnet.MAX_THREADS)
    ]
    assert all(acquired_slots)
    for _ in acquired_slots:
        server._request_slots.release()


def test_main_configures_and_starts_server(monkeypatch):
    server = Mock()
    make_server = Mock(return_value=server)
    monkeypatch.setattr(simple_server, "make_server", make_server)
    basic_config = Mock()
    monkeypatch.setattr(awnet.logging, "basicConfig", basic_config)

    runpy.run_path(str(AWNET_PATH), run_name="__main__")

    basic_config.assert_called_once()
    make_server.assert_called_once()
    assert make_server.call_args.kwargs["server_class"].__name__ == (
        "ThreadingWSGIServer"
    )
    server.serve_forever.assert_called_once_with()
