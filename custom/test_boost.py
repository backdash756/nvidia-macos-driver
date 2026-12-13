#!/usr/bin/env python3
"""Exercise boost staging and retention against the upstream installer fixture."""
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from boost import ASSIGNMENT, CONFIG, DRIVER, ENV, NVK_READ_LIMIT, check_config, check_installed, stage
from port import ROOT, sha256, verify_boost_release


def reject(action, expected):
    try:
        action()
    except ValueError as error:
        assert expected in str(error), error
    else:
        raise AssertionError(f"expected a stop for {expected}")


# Load only the upstream fixture definitions. They use temporary paths for
# the extracted shell block, without invoking the system installer.
upstream_test = ROOT / "tools/test_install_keeps_my_settings.py"
fixture = {"__file__": str(upstream_test)}
source = upstream_test.read_text().split("\nM0, M1 =", 1)[0]
exec(compile(source, str(upstream_test), "exec"), fixture)
migrate = fixture["run"]
start = "# --- my settings, kept on update ---"
end = "# --- end my settings ---"
defaults = b"NVK_NEW=2\n"

with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    config, driver, installer = root / CONFIG, root / DRIVER, root / "install.sh"
    config.parent.mkdir(parents=True)
    config.write_bytes(defaults)
    driver.write_bytes(b"fixture")
    installer.write_bytes(b"fixture")
    plan = {"default_config_sha256": sha256(config), "nvk_sha256": sha256(driver),
            "installer_sha256": sha256(installer)}

    old = f"BOOST=apps\n{start}\nBOOST=apps\nNVK_CUSTOM=1\n{end}\n"
    rc, result, _ = migrate(old, defaults.decode())
    assert rc == 0 and result == f"NVK_NEW=2\n{start}\nNVK_CUSTOM=1\n{end}\n"
    receipt = stage(root, plan)
    assert receipt["staged_config_sha256"] == sha256(config)

    rc, result, _ = migrate(old, config.read_text())
    assert rc == 0 and "NVK_CUSTOM=1" in result
    config.write_text(result)
    with patch.dict(os.environ, {ENV: "apps"}):
        check_installed(root, plan)
    with patch.dict(os.environ, {ENV: "hold"}):
        reject(lambda: check_installed(root, plan), "overrides")

    long_form = f"{start}\nNVRM_610_BOOST=hold\n{end}\n"
    rc, result, _ = migrate(long_form, config.read_text())
    assert rc == 0 and "NVRM_610_BOOST=hold" in result
    reject(lambda: check_config(result.encode()), "can override")
    reject(lambda: check_config(b" NVRM_610_BOOST =hold\n" + ASSIGNMENT + b"\n"), "can override")
    reject(lambda: check_config(b"\0" + ASSIGNMENT + b"\n"), "unshadowed")
    reject(lambda: check_config(b"# BOOST=hold\n" + ASSIGNMENT + b"\n"), "unshadowed")
    reject(lambda: check_config(b"x\n" * NVK_READ_LIMIT + ASSIGNMENT + b"\n"), "read limit")
    reject(lambda: check_config(defaults), "unshadowed")

    reject(lambda: stage(root, plan), "defaults")
    installer.write_bytes(b"changed")
    reject(lambda: stage(root, plan), "installer changed")
    driver.write_bytes(b"changed")
    reject(lambda: check_installed(root, plan), "installed NVK")

with patch("port.subprocess.run") as git_show:
    git_show.return_value.returncode = 0
    git_show.return_value.stdout = b"changed NVK source"
    reject(lambda: verify_boost_release("3.3", "v3.3"), "changed")
reject(lambda: verify_boost_release("unreviewed", "HEAD"), "review upstream")
print("PASS: explicit boost review, installer retention, staged config, installed check and fail-closed cases")
