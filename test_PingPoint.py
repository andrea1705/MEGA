import csv
import json
import sys
from unittest.mock import patch
import pytest

import PingPoint


# Sample mock data used across tests
SAMPLE_META = {
    "org": "AS15169 Google LLC",
    "asn": "AS15169",
    "city": "Mountain View",
    "region": "California",
    "country_name": "United States",
    "country_code": "US",
    "latitude": 37.386,
    "longitude": -122.0838,
    "timezone": "America/Los_Angeles",
}


# ---------------------------------------------------------
# BACKLOG 1 TESTS: Command-Line Flags (parse_args & modes)
# ---------------------------------------------------------

def test_cli_default_flags(monkeypatch):
    """Test Case 1: Running with no flags defaults to dual-stack interactive output."""
    monkeypatch.setattr(sys, "argv", ["PingPoint.py"])
    args = PingPoint.parse_args()
    assert args.json is False
    assert args.ipv4_only is False
    assert args.ipv6_only is False


def test_cli_ipv4_only_and_json_flags(monkeypatch):
    """Test Case 2: Verify --ipv4-only and --json flags parse properly."""
    monkeypatch.setattr(sys, "argv", ["PingPoint.py", "--ipv4-only", "--json"])
    args = PingPoint.parse_args()
    assert args.ipv4_only is True
    assert args.json is True
    assert args.ipv6_only is False


def test_cli_mutually_exclusive_protocol_flags(monkeypatch):
    """Test Case 3: Passing both --ipv4-only and --ipv6-only exits with an error."""
    monkeypatch.setattr(sys, "argv", ["PingPoint.py", "--ipv4-only", "--ipv6-only"])
    with pytest.raises(SystemExit):
        PingPoint.parse_args()


def test_format_report_ipv4_only_mode():
    """Test Case 4: Verify --ipv4-only hides IPv6 line in formatted output."""
    report = PingPoint.format_report(
        "8.8.8.8", "2001:4860:4860::8888", SAMPLE_META, "2026-11-30 12:00:00", mode="ipv4"
    )
    assert "Public IPv4 Address" in report
    assert "8.8.8.8" in report
    assert "Public IPv6 Address" not in report


# ---------------------------------------------------------
# BACKLOG 4 TESTS: File Exports (.txt, .csv, .json)
# ---------------------------------------------------------

def test_export_txt_file(tmp_path, monkeypatch):
    """Test Case 5: Option [1] exports a valid human-readable .txt report."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("builtins.input", lambda _: "1")

    record = PingPoint.build_record("8.8.8.8", "N/A", SAMPLE_META, "2026-11-30 12:00:00")
    report_text = PingPoint.format_report("8.8.8.8", "N/A", SAMPLE_META, "2026-11-30 12:00:00")

    PingPoint.export_report(record, report_text)

    txt_files = list(tmp_path.glob("pingpoint_report_*.txt"))
    assert len(txt_files) == 1
    content = txt_files[0].read_text(encoding="utf-8")
    assert "NETWORK TECHNICIAN IP DIAGNOSTIC REPORT" in content
    assert "8.8.8.8" in content


def test_export_csv_file(tmp_path, monkeypatch):
    """Test Case 6: Option [2] exports and appends structured rows to .csv."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("builtins.input", lambda _: "2")

    record = PingPoint.build_record("8.8.8.8", "N/A", SAMPLE_META, "2026-11-30 12:00:00")
    PingPoint.export_report(record, "dummy report")

    csv_file = tmp_path / "pingpoint_troubleshooting_log.csv"
    assert csv_file.exists()

    with open(csv_file, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
        assert len(rows) == 1
        assert rows[0]["ipv4"] == "8.8.8.8"
        assert rows[0]["asn"] == "AS15169"


def test_export_json_file(tmp_path, monkeypatch):
    """Test Case 7: Option [3] exports valid parseable .json diagnostic data."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("builtins.input", lambda _: "3")

    record = PingPoint.build_record("8.8.8.8", "N/A", SAMPLE_META, "2026-11-30 12:00:00")
    PingPoint.export_report(record, "dummy report")

    json_files = list(tmp_path.glob("pingpoint_report_*.json"))
    assert len(json_files) == 1
    loaded = json.loads(json_files[0].read_text(encoding="utf-8"))
    assert loaded["ipv4"] == "8.8.8.8"
    assert loaded["isp"] == "AS15169 Google LLC"


# ---------------------------------------------------------
# EDGE CASE / ERROR HANDLING TEST
# ---------------------------------------------------------

def test_invalid_ip_metadata_lookup():
    """Test Case 8: Invalid IP strings return a clean error dict instead of crashing."""
    result = PingPoint.get_ip_metadata("Not Detected (No IPv6 route)")
    assert "error" in result
