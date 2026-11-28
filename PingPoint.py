"""
pingpoint.py

Command-line tool that reports the host's public IPv4 and IPv6 addresses
along with ISP, ASN and geolocation details, with support for exporting
diagnostic logs to .txt, .csv, or .json files.

How it works:
1. ipify (api.ipify.org / api6.ipify.org) returns the public IP. The
       IPv4 and IPv6 endpoints are separate, so each is queried on its own.
2. ipapi.co returns ISP, ASN and location data for one of those IPs.
3. The results are printed as a report. The user can export the report
   (.txt, .csv, .json), refresh, or quit.

Requirements:
    Python 3.8+ and the "requests" package (pip install requests).
    No API keys are needed, but ipapi.co limits free usage, so repeated
    refreshes may eventually return a rate-limit error.

Usage:
    python pingpoint.py
"""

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


def get_public_ip(endpoint, ip_version):
    """
    Query an ipify endpoint and return the public IP as a string.

    endpoint:   URL to query (IPV4_ENDPOINT or IPV6_ENDPOINT).
    ip_version: "IPv4" or "IPv6", used only in the error messages.

    This function never raises. On failure it returns a human-readable
    message instead of an IP, and the rest of the program treats any
    string containing a space as "not a valid IP". If you change these
    messages, keep that in mind (see main() and get_ip_metadata()).
    """
    try:
        response = requests.get(endpoint, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        return response.json().get("ip", "Unavailable")
    except requests.exceptions.ConnectionError:
        # Usually means the network has no route for this IP version,
        # most often because the ISP or router doesn't support IPv6.
        return f"Not Detected (No {ip_version} route)"
    except requests.exceptions.Timeout:
        return f"Timeout ({ip_version} request exceeded {REQUEST_TIMEOUT}s)"
    except requests.exceptions.RequestException as err:
        # Catch-all for anything else (bad status code, invalid JSON, etc.)
        return f"Error ({err})"


def get_ip_metadata(ip_address):
    """
    Look up ISP, ASN and geolocation data for an IP using ipapi.co.

    Returns the parsed JSON dict on success. On any failure it returns
    {"error": "<message>"}, so callers only need to check for the
    "error" key.
    """
    # A space means get_public_ip() returned an error message, not an IP.
    if not ip_address or " " in ip_address:
        return {"error": "Valid IP required for metadata lookup."}

    url = f"{GEO_BASE_URL}/{ip_address}/json/"
    # ipapi.co may reject requests that have no User-Agent.
    headers = {"User-Agent": "DEVASC-NetTech-IP-Tool/1.0"}

    try:
        response = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        data = response.json()
    except requests.exceptions.RequestException as err:
        return {"error": f"Metadata fetch failed: {err}"}

    # ipapi.co can return HTTP 200 with {"error": true, "reason": "..."}
    # (for example when the rate limit is hit), so check the body as well.
    if data.get("error"):
        return {"error": data.get("reason", "API returned an error.")}
    return data


def format_report(ipv4, ipv6, meta, timestamp):
    """
    Build the formatted diagnostic report string so both the terminal
    display and .txt file export use the exact same layout.
    """
    border = "=" * 62
    lines = [
        border,
        "  NETWORK TECHNICIAN IP DIAGNOSTIC REPORT",
        f"  Generated: {timestamp}",
        border,
        f"  {'Public IPv4 Address':<24}: {ipv4}",
        f"  {'Public IPv6 Address':<24}: {ipv6}",
        "-" * 62,
    ]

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


def export_report(ipv4, ipv6, meta, timestamp, report_text):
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

    # Build a normalized dictionary for CSV and JSON exports
    record = {
        "timestamp": timestamp,
        "ipv4": ipv4,
        "ipv6": ipv6,
        "isp": meta.get("org", "N/A") if "error" not in meta else meta["error"],
        "asn": meta.get("asn", "N/A") if "error" not in meta else "N/A",
        "city": meta.get("city", "N/A") if "error" not in meta else "N/A",
        "region": meta.get("region", "N/A") if "error" not in meta else "N/A",
        "country": meta.get("country_name", "N/A") if "error" not in meta else "N/A",
        "country_code": meta.get("country_code", "N/A") if "error" not in meta else "N/A",
        "latitude": meta.get("latitude", "N/A") if "error" not in meta else "N/A",
        "longitude": meta.get("longitude", "N/A") if "error" not in meta else "N/A",
        "timezone": meta.get("timezone", "N/A") if "error" not in meta else "N/A",
    }

    try:
        if fmt_choice == "1":
            filename = f"pingpoint_report_{file_stamp}.txt"
            with open(filename, "w", encoding="utf-8") as file:
                file.write(report_text + "\n")

        elif fmt_choice == "2":
            # Uses a consistent log filename so repeated exports append rows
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
    Run the tool: fetch IPs, look up metadata, print the report, then
    ask whether to export, refresh, or quit. Loops until the user quits.
    """
    print("Initializing IPv4/IPv6 Diagnostic Tool...")

    while True:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ipv4 = get_public_ip(IPV4_ENDPOINT, "IPv4")
        ipv6 = get_public_ip(IPV6_ENDPOINT, "IPv6")

        # Metadata is looked up for one IP only. IPv4 is preferred; IPv6 is
        # the fallback when IPv4 failed (a failed result contains a space).
        target_ip = ipv4 if " " not in ipv4 else ipv6
        meta = get_ip_metadata(target_ip)

        report_text = format_report(ipv4, ipv6, meta, timestamp)
        display_report(report_text)

        while True:
            choice = input(
                "Press [E] to export log, [R] to refresh, or [Q] to quit: "
            ).strip().lower()

            if choice == "e":
                export_report(ipv4, ipv6, meta, timestamp, report_text)
            elif choice == "r":
                break
            elif choice == "q":
                print("Exiting IP Diagnostic Tool.")
                sys.exit(0)
            else:
                print("Invalid option. Please enter E, R, or Q.")


if __name__ == "__main__":
    main()