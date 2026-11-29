"""
pingpoint.py

Command-line tool that reports the host's public IPv4 and IPv6 addresses
along with ISP, ASN and geolocation details, with support for CLI flags
(--json, --ipv4-only, --ipv6-only) and exporting diagnostic logs.

How it works:
1. Parses optional CLI flags using Python's built-in argparse module.
2. ipify (api.ipify.org / api6.ipify.org) returns the requested public IP(s).
3. ipapi.co returns ISP, ASN and location data for the detected IP.
4. Outputs either raw JSON (and exits) or an interactive terminal report
   where the technician can export (.txt, .csv, .json), refresh, or quit.

Requirements:
    Python 3.8+ and the "requests" package (pip install requests).

Usage:
    python pingpoint.py
    python pingpoint.py --json
    python pingpoint.py --ipv4-only
    python pingpoint.py --ipv6-only --json
"""

import argparse
import csv
import json
import os
import sys
from datetime import datetime

import requests

# ipify returns {"ip": "<address>"}. The api6 host only answers over IPv6,
# which is how we tell whether the network has IPv6 connectivity.
IPV4_ENDPOINT = "https://api.ipify.org?format=json"
IPV6_ENDPOINT = "https://api6.ipify.org?format=json"

# ipapi.co lookup URL is built as {base}/{ip}/json/
GEO_BASE_URL = "https://ipapi.co"

# Seconds to wait before giving up on a request, so a dead route
# doesn't leave the tool hanging.
REQUEST_TIMEOUT = 5


def parse_args():
    """
    Parse command-line flags for customizing output format and IP protocol scope.
    """
    parser = argparse.ArgumentParser(
        description="Pingpoint: IPv4/IPv6 Network Technician Diagnostic Tool"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results as raw JSON to stdout and exit (ideal for scripting).",
    )

    # Prevent passing both --ipv4-only and --ipv6-only at the same time
    protocol_group = parser.add_mutually_exclusive_group()
    protocol_group.add_argument(
        "--ipv4-only",
        action="store_true",
        help="Query and display only the public IPv4 address.",
    )
    protocol_group.add_argument(
        "--ipv6-only",
        action="store_true",
        help="Query and display only the public IPv6 address.",
    )

    return parser.parse_args()


def get_public_ip(endpoint, ip_version):
    """
    Query an ipify endpoint and return the public IP as a string.

    This function never raises. On failure it returns a human-readable
    message instead of an IP, and the rest of the program treats any
    string containing a space as "not a valid IP".
    """
    try:
        response = requests.get(endpoint, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        return response.json().get("ip", "Unavailable")
    except requests.exceptions.ConnectionError:
        return f"Not Detected (No {ip_version} route)"
    except requests.exceptions.Timeout:
        return f"Timeout ({ip_version} request exceeded {REQUEST_TIMEOUT}s)"
    except requests.exceptions.RequestException as err:
        return f"Error ({err})"


def get_ip_metadata(ip_address):
    """
    Look up ISP, ASN and geolocation data for an IP using ipapi.co.

    Returns the parsed JSON dict on success, or {"error": "<message>"} on failure.
    """
    if not ip_address or " " in ip_address:
        return {"error": "Valid IP required for metadata lookup."}

    url = f"{GEO_BASE_URL}/{ip_address}/json/"
    headers = {"User-Agent": "DEVASC-NetTech-IP-Tool/1.0"}

    try:
        response = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        data = response.json()
    except requests.exceptions.RequestException as err:
        return {"error": f"Metadata fetch failed: {err}"}

    if data.get("error"):
        return {"error": data.get("reason", "API returned an error.")}
    return data


def build_record(ipv4, ipv6, meta, timestamp):
    """
    Build a normalized dictionary of diagnostic fields used by --json,
    CSV export, and JSON file export.
    """
    has_error = "error" in meta
    return {
        "timestamp": timestamp,
        "ipv4": ipv4,
        "ipv6": ipv6,
        "isp": meta["error"] if has_error else meta.get("org", "N/A"),
        "asn": "N/A" if has_error else meta.get("asn", "N/A"),
        "city": "N/A" if has_error else meta.get("city", "N/A"),
        "region": "N/A" if has_error else meta.get("region", "N/A"),
        "country": "N/A" if has_error else meta.get("country_name", "N/A"),
        "country_code": "N/A" if has_error else meta.get("country_code", "N/A"),
        "latitude": "N/A" if has_error else meta.get("latitude", "N/A"),
        "longitude": "N/A" if has_error else meta.get("longitude", "N/A"),
        "timezone": "N/A" if has_error else meta.get("timezone", "N/A"),
    }


def format_report(ipv4, ipv6, meta, timestamp, mode="dual"):
    """
    Build the formatted diagnostic report string for terminal display and .txt export.
    """
    border = "=" * 62
    lines = [
        border,
        "  NETWORK TECHNICIAN IP DIAGNOSTIC REPORT",
        f"  Generated: {timestamp}",
        border,
    ]

    if mode in ("dual", "ipv4"):
        lines.append(f"  {'Public IPv4 Address':<24}: {ipv4}")
    if mode in ("dual", "ipv6"):
        lines.append(f"  {'Public IPv6 Address':<24}: {ipv6}")

    lines.append("-" * 62)

    if "error" in meta:
        lines.append(f"  {'Network Metadata':<24}: {meta['error']}")
    else:
        country = f"{meta.get('country_name', 'N/A')} ({meta.get('country_code', 'N/A')})"
        coords = f"{meta.get('latitude', 'N/A')}, {meta.get('longitude', 'N/A')}"
        location = f"{meta.get('city', 'N/A')}, {meta.get('region', 'N/A')}"

        lines.extend([
            f"  {'ISP / Organization':<24}: {meta.get('org', 'N/A')}",
            f"  {'ASN':<24}: {meta.get('asn', 'N/A')}",
            f"  {'City / Region':<24}: {location}",
            f"  {'Country':<24}: {country}",
            f"  {'Coordinates (Lat, Lon)':<24}: {coords}",
            f"  {'Timezone':<24}: {meta.get('timezone', 'N/A')}",
        ])

    lines.append(border)
    return "\n".join(lines)


def display_report(report_text):
    """
    Print the formatted diagnostic report to the terminal.
    """
    print(f"\n{report_text}\n")


def export_report(record, report_text):
    """
    Prompt the technician for a file format (.txt, .csv, or .json) and
    save the current diagnostic snapshot to disk.
    """
    print("\nSelect export format:")
    print("  [1] Plain Text (.txt)  - Human-readable report")
    print("  [2] CSV Log (.csv)     - Appends row for spreadsheet tracking")
    print("  [3] JSON Data (.json)  - Structured log for automation/APIs")

    fmt_choice = input("Enter choice (1/2/3) or press Enter to cancel: ").strip()
    if fmt_choice not in {"1", "2", "3"}:
        print("Export cancelled.\n")
        return

    file_stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    try:
        if fmt_choice == "1":
            filename = f"pingpoint_report_{file_stamp}.txt"
            with open(filename, "w", encoding="utf-8") as file:
                file.write(report_text + "\n")

        elif fmt_choice == "2":
            filename = "pingpoint_troubleshooting_log.csv"
            file_exists = os.path.isfile(filename)
            with open(filename, "a", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=record.keys())
                if not file_exists:
                    writer.writeheader()
                writer.writerow(record)

        elif fmt_choice == "3":
            filename = f"pingpoint_report_{file_stamp}.json"
            with open(filename, "w", encoding="utf-8") as file:
                json.dump(record, file, indent=4)

        print(f"Successfully exported log to: {os.path.abspath(filename)}\n")
    except OSError as err:
        print(f"Failed to export file: {err}\n")


def main():
    """
    Run the tool using any provided CLI flags.
    """
    args = parse_args()

    if args.ipv4_only:
        mode = "ipv4"
    elif args.ipv6_only:
        mode = "ipv6"
    else:
        mode = "dual"

    # Suppress startup banner when --json is used so stdout remains valid JSON
    if not args.json:
        print("Initializing IPv4/IPv6 Diagnostic Tool...")

    while True:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        ipv4 = (
            get_public_ip(IPV4_ENDPOINT, "IPv4")
            if mode in ("dual", "ipv4")
            else "Skipped (--ipv6-only)"
        )
        ipv6 = (
            get_public_ip(IPV6_ENDPOINT, "IPv6")
            if mode in ("dual", "ipv6")
            else "Skipped (--ipv4-only)"
        )

        # Select target IP for geolocation/ISP lookup based on active mode
        if mode == "ipv6":
            target_ip = ipv6
        else:
            target_ip = ipv4 if " " not in ipv4 else ipv6

        meta = get_ip_metadata(target_ip)
        record = build_record(ipv4, ipv6, meta, timestamp)

        # --json outputs clean JSON directly to stdout and exits immediately
        if args.json:
            print(json.dumps(record, indent=4))
            sys.exit(0)

        report_text = format_report(ipv4, ipv6, meta, timestamp, mode=mode)
        display_report(report_text)

        while True:
            choice = input(
                "Press [E] to export log, [R] to refresh, or [Q] to quit: "
            ).strip().lower()

            if choice == "e":
                export_report(record, report_text)
            elif choice == "r":
                break
            elif choice == "q":
                print("Exiting IP Diagnostic Tool.")
                sys.exit(0)
            else:
                print("Invalid option. Please enter E, R, or Q.")


if __name__ == "__main__":
    main()