"""Check Xcode arguments, product selection and launch ordering without using a device."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "target" / "scoop-ios"

CHILD = r"""
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
with Path(os.environ["LOG"]).open("a") as log:
    log.write(json.dumps([Path(sys.argv[0]).name, *args]) + "\n")
if args[-1] == "build" and os.environ.get("FAIL_BUILD"):
    print("failed to compile", file=sys.stderr)
    sys.exit(5)
if args[-2:] == ["-showBuildSettings", "-json"]:
    print(json.dumps([
        {"target": "Build Scoop", "buildSettings": {}},
        {"target": "App", "buildSettings": {
            "TARGET_BUILD_DIR": "/App Products", "WRAPPER_NAME": "My App.app",
            "PRODUCT_BUNDLE_IDENTIFIER": "org.example.app"
        }}
    ]))
"""


class CliTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.log = self.root / "log"
        self.project = self.root / "Counter 示例"
        for name in ["xcodebuild", "xcrun"]:
            script = self.root / name
            script.write_text("#!/usr/bin/env python3\n" + CHILD, encoding="utf-8")
            script.chmod(0o755)
        self.env = dict(
            os.environ, LOG=str(self.log), PATH=str(self.root) + os.pathsep + os.environ["PATH"]
        )
        self.invoke("new", "--name", "counter", "--group", "dev.example")

    def invoke(self, action, *args, code=0, **env):
        result = subprocess.run(
            [TOOL, action, self.project, *args],
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_new_uses_selected_toolchain(self):
        for key in ("SCOOP_EXECUTABLE", "SCOOP_DRIVER", "SCOOP_SYSROOT"):
            self.env.pop(key, None)
        for manager in ("scoopup", "scoop-install"):
            with self.subTest(manager=manager):
                home = self.root / manager
                (home / "bin").mkdir(parents=True)
                (home / "bin/scoop").touch()
                command = home / "bin" / manager
                command.write_text(
                    '#!/bin/sh\n[ "$1" = show ] && [ "$2" = --home ] || exit 1\n'
                    'echo "Root: $3/toolchains/selected"\n'
                )
                command.chmod(0o755)
                self.project = home / "counter"
                self.invoke("new", "--group", "dev.example", SCOOP_HOME=str(home))
                local = (self.project / "ios/Local.xcconfig").read_text().splitlines()
                root = home / "toolchains/selected"
                self.assertIn(f"SCOOP_TOOLCHAIN_ROOT = {root}", local)
                self.assertIn(f"SCOOP_EXECUTABLE = {root}/bin/scoop", local)

    def test_deployment_default_and_project_override(self):
        config = self.project / "ios/App.xcconfig"
        template = config.read_text()
        default = "IPHONEOS_DEPLOYMENT_TARGET = 17.4"
        self.assertIn(default, template.splitlines())
        custom = template.replace(default, "IPHONEOS_DEPLOYMENT_TARGET = 17.0")
        config.write_text(custom)
        self.env.pop("IPHONEOS_DEPLOYMENT_TARGET", None)
        self.invoke("build")
        self.assertEqual(config.read_text(), custom)
        build, _ = self.calls()
        self.assertFalse(any(arg.startswith("IPHONEOS_DEPLOYMENT_TARGET=") for arg in build))

    def test_unsigned_device_build(self):
        derived = self.root / "Build Here"
        result = self.invoke(
            "build",
            "--sdk=device",
            "--release",
            "--no-sign",
            "--derived-data",
            derived,
            "--ios-deployment-target",
            "18.0",
            IPHONEOS_DEPLOYMENT_TARGET="17.0",
        )
        self.assertEqual(result.stdout.strip(), "/App Products/My App.app")
        build, settings = self.calls()
        self.assertEqual(build[:-1], settings[:-2])
        self.assertIn("generic/platform=iOS", build)
        self.assertIn("Release", build)
        self.assertIn("IPHONEOS_DEPLOYMENT_TARGET=18.0", build)
        self.assertNotIn("IPHONEOS_DEPLOYMENT_TARGET=17.0", build)
        self.assertIn(str(derived), build)
        self.assertIn("CODE_SIGNING_ALLOWED=NO", build)
        self.assertNotIn("-allowProvisioningUpdates", build)

    def test_simulator_launch(self):
        self.invoke("run", "--simulator", "SIM", IPHONEOS_DEPLOYMENT_TARGET="17.1")
        build, _, boot, install, launch = self.calls()
        self.assertIn("platform=iOS Simulator,id=SIM", build)
        self.assertIn("IPHONEOS_DEPLOYMENT_TARGET=17.1", build)
        self.assertIn("Debug", build)
        self.assertEqual(boot, ["xcrun", "simctl", "bootstatus", "SIM", "-b"])
        self.assertEqual(install, ["xcrun", "simctl", "install", "SIM", "/App Products/My App.app"])
        self.assertEqual(
            launch,
            ["xcrun", "simctl", "launch", "--terminate-running-process", "SIM", "org.example.app"],
        )

    def test_device_launch(self):
        self.invoke("run", "--device", "PHONE")
        build, _, install, launch = self.calls()
        self.assertIn("-allowProvisioningUpdates", build)
        self.assertIn("platform=iOS,id=PHONE", build)
        self.assertEqual(
            install,
            [
                "xcrun",
                "devicectl",
                "device",
                "install",
                "app",
                "--device",
                "PHONE",
                "/App Products/My App.app",
            ],
        )
        self.assertEqual(
            launch,
            [
                "xcrun",
                "devicectl",
                "device",
                "process",
                "launch",
                "--device",
                "PHONE",
                "--terminate-existing",
                "org.example.app",
            ],
        )

    def test_errors_stop_before_install(self):
        self.invoke("run", "--simulator", "SIM", "--device", "PHONE", code=2)
        self.assertFalse(self.log.exists())
        failed = self.invoke("run", "--device", "PHONE", code=1, FAIL_BUILD="1")
        self.assertIn("failed to compile", failed.stderr)
        self.assertEqual(len(self.calls()), 1)


if __name__ == "__main__":
    unittest.main()
