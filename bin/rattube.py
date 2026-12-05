#!/usr/bin/env python3
"""Explicit RAT-TUBE version checks and private-terminal installs for OmaRoku."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

PROJECT = Path.home() / "rat-tube"
VERSION = re.compile(r"^\d{1,6}\.\d{1,6}\.\d{1,6}$")


def installer_module():
    script = PROJECT / "tools/install_roku.py"
    spec = importlib.util.spec_from_file_location("rattube_installer", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def package_version(archive):
    with zipfile.ZipFile(archive) as package:
        info = package.getinfo("manifest")
        if info.file_size > 16384:
            raise ValueError("Manifest too large")
        manifest = dict(line.split("=", 1) for line in package.read(info).decode().splitlines() if "=" in line)
    version = ".".join(manifest[key] for key in ("major_version", "minor_version", "build_version"))
    if not VERSION.fullmatch(version):
        raise ValueError("Invalid package version")
    return version


def read_xml(url):
    # Fixed local targets only, bypassing proxy environment variables.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=2.5) as response:
        body = response.read(262145)
    if len(body) > 262144:
        raise ValueError("Response too large")
    return ET.fromstring(body)


def probe(target):
    key, (address, name, model) = target
    result = {"target": key, "name": name, "address": address, "version": "", "error": ""}
    try:
        base = "http://" + address + ":8060"
        info = read_xml(base + "/query/device-info")
        actual_name = info.findtext("user-device-name") or info.findtext("friendly-device-name")
        if actual_name not in (name, "Roku " + name) or info.findtext("model-name") != model:
            result["error"] = "wrong_device"
            return result
        apps = read_xml(base + "/query/apps")
        app = next((a for a in apps.findall("app") if a.get("id") == "dev" and (a.text or "").strip() == "RAT-TUBE"), None)
        if app is None:
            result["error"] = "not_installed"
        elif VERSION.fullmatch(app.get("version", "")):
            result["version"] = app.get("version")
        else:
            result["error"] = "invalid_version"
    except (OSError, ValueError, ET.ParseError):
        result["error"] = "unreachable"
    return result


def versions(module, check=False):
    result = {"packageVersion": "", "devices": [], "error": "", "checkedAt": ""}
    try:
        result["packageVersion"] = package_version(module.ARCHIVE)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        result["error"] = "package_missing"
    if check:
        with ThreadPoolExecutor(max_workers=2) as pool:
            result["devices"] = list(pool.map(probe, module.TARGETS.items()))
        result["checkedAt"] = datetime.now().astimezone().strftime("%H:%M")
    return result


def terminal_command(target):
    return ["xdg-terminal-exec", "--title=RAT-TUBE-Update", "--hold", "--", sys.executable, str(Path(__file__).resolve()), "install", target]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    v = sub.add_parser("versions")
    v.add_argument("--check", action="store_true", help="Explicitly query both TVs; otherwise only inspect the local package")
    for action in ("update", "install"):
        p = sub.add_parser(action)
        p.add_argument("target", choices=("graceland", "kickmistie", "both"))
    args = parser.parse_args()
    try:
        module = installer_module()
    except (OSError, ImportError):
        print(json.dumps({"error": "project_missing"}))
        return 1
    if args.command == "versions":
        print(json.dumps(versions(module, args.check)))
        return 0
    if args.command == "update":
        os.execvp("xdg-terminal-exec", terminal_command(args.target))
    targets = list(module.TARGETS) if args.target == "both" else [args.target]
    for target in targets:
        result = subprocess.run([sys.executable, str(PROJECT / "tools/install_roku.py"), "--tv", target])
        if result.returncode:
            return result.returncode
    print("\nFinished. Use Check TV versions in OmaRoku to confirm each TV.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
