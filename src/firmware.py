# MIT License
#
# Copyright (c) 2026 Felix
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#
# SPDX-License-Identifier: MIT

from __future__ import annotations

import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request

from dataclasses import dataclass
from pathlib import Path
from typing import Callable


MSI_URL = (
    "https://download.microsoft.com/download/"
    "b7ca2c3f-d320-4795-be0f-529a0117abb4/"
    "SurfaceLaptop7_ARM_Win11_26100_26.011.9344.0.msi"
)
MSI_DOWNLOAD_PAGE = "https://www.microsoft.com/en-us/download/details.aspx?id=105858"

FIRMWARE_FILES = [
    "adsp_dtbs.elf",
    "adspr.jsn",
    "adsps.jsn",
    "adspua.jsn",
    "battmgr.jsn",
    "cdsp_dtbs.elf",
    "cdspr.jsn",
    "qcadsp8380.mbn",
    "qccdsp8380.mbn",
    "qcdxkmsuc8380.mbn",
]

OPTIONAL_FIRMWARE_FILES = [
    "qcwlan8380.mbn",
    "qcwlan8380_pci.mbn",
    "qcbtfw8380.mbn",
]

DEVICE_PATH = "microsoft/Romulus"
FIRMWARE_INSTALL_PATH = Path(
    f"/lib/firmware/updates/qcom/x1e80100/{DEVICE_PATH}"
)

INSTALL_HELPER = r"""
import os
import shutil
import sys

target = sys.argv[1]
sources = sys.argv[2:]

os.makedirs(target, exist_ok=True)
print(f"Created target directory: {target}")

for source in sources:
    destination = os.path.join(target, os.path.basename(source))
    shutil.copy2(source, destination)
    print(f"Installed {os.path.basename(source)}")
"""


@dataclass(frozen=True)
class DependencyPrompt:
    heading: str
    body: str


@dataclass(frozen=True)
class FirmwareOperationResult:
    action: str
    dry_run: bool
    installed_files: list[str]
    required_found: int
    optional_found: int
    summary_heading: str
    summary_body: str


class FirmwareOperationError(RuntimeError):
    """Raised when the firmware operation cannot complete."""


class MissingDependencyError(FirmwareOperationError):
    """Raised when a required dependency is not installed."""

    def __init__(self, prompt: DependencyPrompt):
        super().__init__(prompt.body)
        self.prompt = prompt


def build_msitools_prompt() -> DependencyPrompt:
    install_hint = 'Install the "msitools" package from your distribution.'
    if shutil.which("apt"):
        install_hint = "sudo apt install msitools"
    elif shutil.which("dnf"):
        install_hint = "sudo dnf install msitools"

    if Path("/.flatpak-info").exists():
        body = (
            "The app is running inside a Flatpak sandbox, so host-installed "
            "`msitools` is not visible here.\n\n"
            "Fix: add `msitools` to the Flatpak manifest and rebuild the app, "
            "or explicitly invoke a host helper via `flatpak-spawn --host`."
        )
        return DependencyPrompt("Missing MSI Tools In Flatpak", body)

    body = (
        "The firmware workflow requires `msiextract`, which is provided by "
        "`msitools`.\n\n"
        f"Recommended command:\n{install_hint}"
    )
    return DependencyPrompt("Missing MSI Tools", body)


def get_missing_dependency_prompt() -> DependencyPrompt | None:
    if shutil.which("msiextract") is None:
        return build_msitools_prompt()
    if shutil.which("pkexec") is None:
        return DependencyPrompt(
            "Missing Privilege Escalation Tool",
            "This workflow requires `pkexec` to install firmware into "
            f"`{FIRMWARE_INSTALL_PATH}`.",
        )
    return None


class SurfaceLaptop7FirmwareManager:
    def __init__(
        self,
        log_callback: Callable[[str], None],
        progress_callback: Callable[[float, str], None],
    ):
        self.log_callback = log_callback
        self.progress_callback = progress_callback

    def _log(self, message: str) -> None:
        self.log_callback(message)

    def _progress(self, fraction: float, status: str) -> None:
        self.progress_callback(max(0.0, min(fraction, 1.0)), status)

    def _ensure_dependencies(self) -> None:
        prompt = get_missing_dependency_prompt()
        if prompt is not None:
            raise MissingDependencyError(prompt)

    def _download_msi(self, destination: Path) -> None:
        self._log("Downloading Surface Laptop 7 firmware package from Microsoft.")
        request = urllib.request.Request(
            MSI_URL,
            headers={"User-Agent": "Mozilla/5.0 (Linux; aarch64) Python/3"},
        )

        try:
            with urllib.request.urlopen(request) as response:
                total_size = int(response.headers.get("Content-Length", 0))
                downloaded = 0
                block_size = 8192
                last_logged_percent = -10

                with destination.open("wb") as handle:
                    while True:
                        chunk = response.read(block_size)
                        if not chunk:
                            break

                        handle.write(chunk)
                        downloaded += len(chunk)

                        if total_size > 0:
                            percent = int((downloaded / total_size) * 100)
                            size_mb = downloaded / (1024 * 1024)
                            total_mb = total_size / (1024 * 1024)
                            fraction = 0.08 + (downloaded / total_size) * 0.42
                            status = (
                                f"Downloading MSI package: "
                                f"{size_mb:.1f}/{total_mb:.1f} MB ({percent}%)"
                            )
                            self._progress(fraction, status)

                            if percent >= last_logged_percent + 10:
                                last_logged_percent = percent
                                self._log(status)

                size_mb = downloaded / (1024 * 1024)
                self._log(f"Download complete ({size_mb:.1f} MB).")
        except urllib.error.URLError as error:
            raise FirmwareOperationError(
                "Failed to download the MSI package.\n\n"
                f"Microsoft download page:\n{MSI_DOWNLOAD_PAGE}\n\n"
                f"Error: {error}"
            ) from error
        except OSError as error:
            raise FirmwareOperationError(
                f"Failed to write the MSI package to disk: {error}"
            ) from error

    def _extract_msi(self, msi_path: Path, extract_dir: Path) -> None:
        self._progress(0.55, "Extracting MSI package with msiextract")
        self._log("Extracting MSI package with msiextract.")
        extract_dir.mkdir(parents=True, exist_ok=True)

        result = subprocess.run(
            ["msiextract", "-C", str(extract_dir), str(msi_path)],
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode != 0:
            error_output = result.stderr.strip() or result.stdout.strip()
            raise FirmwareOperationError(
                "msiextract failed while unpacking the firmware package.\n\n"
                f"{error_output}"
            )

        self._log("MSI extraction complete.")

    def _find_firmware_files(self, search_dir: Path) -> dict[str, Path]:
        self._progress(0.72, "Searching extracted files for firmware payloads")
        self._log(f"Scanning extracted files under {search_dir}.")

        found_files: dict[str, Path] = {}
        for firmware_name in FIRMWARE_FILES + OPTIONAL_FIRMWARE_FILES:
            matches = list(search_dir.rglob(firmware_name))
            if matches:
                matches.sort(key=lambda path: path.stat().st_mtime, reverse=True)
                found_files[firmware_name] = matches[0]
                self._log(f"Found {firmware_name} at {matches[0]}")
            else:
                self._log(f"Missing {firmware_name}")

        return found_files

    def _run_privileged_install(self, found_files: dict[str, Path]) -> None:
        self._progress(0.84, "Installing firmware files with administrator privileges")
        self._log(f"Installing firmware into {FIRMWARE_INSTALL_PATH}.")

        result = subprocess.run(
            [
                "pkexec",
                "/usr/bin/python3",
                "-c",
                INSTALL_HELPER,
                str(FIRMWARE_INSTALL_PATH),
                *[str(path) for path in found_files.values()],
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode != 0:
            error_output = result.stderr.strip() or result.stdout.strip()
            raise FirmwareOperationError(
                "Firmware installation failed during privilege escalation.\n\n"
                f"{error_output}"
            )

        for line in result.stdout.splitlines():
            if line.strip():
                self._log(line.strip())

    def _run_dry_run(self, found_files: dict[str, Path]) -> None:
        self._progress(0.84, "Requesting administrator privileges for dry run")
        self._log("Dry run is enabled. Requesting administrator privileges only.")

        result = subprocess.run(
            ["pkexec", "/usr/bin/true"],
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode != 0:
            error_output = result.stderr.strip() or result.stdout.strip()
            raise FirmwareOperationError(
                "Administrator authorization failed for the dry run.\n\n"
                f"{error_output}"
            )

        self._log("Privilege escalation succeeded. No files were installed.")
        self._log(
            "Dry run skipped target directory creation and firmware file copy."
        )

    def run(self, action: str, dry_run: bool) -> FirmwareOperationResult:
        self._progress(0.02, "Checking required tools")
        self._log(f"Starting firmware {action}.")
        self._log(f"Dry run mode: {'enabled' if dry_run else 'disabled'}")
        self._ensure_dependencies()

        temp_dir = Path(tempfile.mkdtemp(prefix="surface_fw_"))
        self._log(f"Created temporary workspace at {temp_dir}")

        try:
            msi_path = temp_dir / "SurfaceLaptop7.msi"
            self._download_msi(msi_path)

            extract_dir = temp_dir / "extracted"
            self._extract_msi(msi_path, extract_dir)

            found_files = self._find_firmware_files(extract_dir)
            if not found_files:
                raise FirmwareOperationError(
                    "No firmware files were found in the extracted MSI package."
                )

            required_found = sum(
                1 for firmware_name in FIRMWARE_FILES if firmware_name in found_files
            )
            optional_found = sum(
                1
                for firmware_name in OPTIONAL_FIRMWARE_FILES
                if firmware_name in found_files
            )

            self._log(
                f"Found {required_found}/{len(FIRMWARE_FILES)} required firmware files."
            )
            self._log(
                f"Found {optional_found}/{len(OPTIONAL_FIRMWARE_FILES)} optional firmware files."
            )

            if dry_run:
                self._run_dry_run(found_files)
                summary_heading = "Dry Run Complete"
                summary_body = (
                    "Administrator authorization succeeded, but dry run mode "
                    "skipped all filesystem changes.\n\n"
                    f"Would have installed {len(found_files)} firmware files to:\n"
                    f"{FIRMWARE_INSTALL_PATH}\n\n"
                    "Files:\n"
                    + "\n".join(f"- {name}" for name in sorted(found_files))
                )
            else:
                self._run_privileged_install(found_files)
                summary_heading = (
                    "Firmware Updated" if action == "update" else "Firmware Installed"
                )
                summary_body = (
                    f"Installed {len(found_files)} firmware files to:\n"
                    f"{FIRMWARE_INSTALL_PATH}\n\n"
                    "Rebuild your initramfs if your distribution requires it."
                )

            self._progress(1.0, f"Firmware {action} complete")
            self._log(f"Firmware {action} completed successfully.")

            return FirmwareOperationResult(
                action=action,
                dry_run=dry_run,
                installed_files=sorted(found_files),
                required_found=required_found,
                optional_found=optional_found,
                summary_heading=summary_heading,
                summary_body=summary_body,
            )
        finally:
            self._log(f"Cleaning up temporary workspace at {temp_dir}")
            shutil.rmtree(temp_dir, ignore_errors=True)
