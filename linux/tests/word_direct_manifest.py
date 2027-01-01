"""The Word extension can act only on its declared HTTPS editor hosts."""
import json
import hashlib
import sys
from pathlib import Path
from html.parser import HTMLParser


class PopupScripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.files = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.files.append(dict(attrs).get("src"))


def check(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    assert manifest["manifest_version"] == 3
    # Locally packaged conversion data. No clipboard, debugging or network permissions.
    assert set(manifest["permissions"]) == {"storage", "nativeMessaging"}
    worker = manifest["background"]["service_worker"]
    assert Path(worker).name == worker
    digest = hashlib.sha256((directory / worker).read_bytes()).hexdigest()
    assert manifest["background"] == {"service_worker": f"worker-{digest}.js"}
    for key in ( "host_permissions", "optional_permissions", "optional_host_permissions",
                "externally_connectable", "web_accessible_resources"):
        assert not manifest.get(key), key
    script, = manifest["content_scripts"]
    assert set(script["matches"]) == {"https://word.cloud.microsoft/*", "https://word.office.com/*",
                                     "https://onedrive.live.com/*", "https://word-edit.officeapps.live.com/*",
                                     "https://*.word-edit.officeapps.live.com/*"}
    assert script["js"] == ["encoding-data.js", "encoding.js", "corrections-data.js", "shortcuts.js", "passage.js", "content.js"]
    assert script["css"] == ["passage.css"]
    assert script.get("world", "ISOLATED") == "ISOLATED"
    assert script["all_frames"] and script["run_at"] == "document_start"
    popup = directory / manifest["action"]["default_popup"]
    p = PopupScripts()
    p.feed(popup.read_text())
    assert p.files == ["diagnostics.js"]
    for name in script["js"] + script["css"] + p.files:
        assert Path(name).name == name and (directory / name).is_file(), name


if __name__ == "__main__":
    check(Path(sys.argv[1]))
