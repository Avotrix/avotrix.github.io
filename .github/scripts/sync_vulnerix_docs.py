"""Sync Vulnerix release READMEs into vulnerix-docs/<version>/.

- New release  -> new version folder + entry at the top of the version list (newest first).
- README changed in an already-synced release -> content.md updated.
- Folders that existed before the first sync are left as they are.
README source: README.md inside the release's first .zip asset,
falling back to README.md in the repo at the release tag.
"""
import hashlib, io, json, os, re, urllib.request, zipfile

REPO = "Avotrix/Vulnerix"
DOCS = "vulnerix-docs"
STATE = os.path.join(DOCS, "sync-state.json")
TEMPLATE = os.path.join(DOCS, "2.0.1", "index.html")
MARKER = "<!-- NEW_VERSION -->"
TOKEN = os.environ.get("GITHUB_TOKEN", "")


def get(url, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "docs-sync"})
    if TOKEN and "api.github.com" in url:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def readme_from_zip(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n.split("/")[-1].lower() == "readme.md"]
        if not names:
            return None
        names.sort(key=lambda n: n.count("/"))
        return z.read(names[0]).decode("utf-8", "replace")


def readme_for(rel):
    for a in rel.get("assets", []):
        if a["name"].lower().endswith(".zip"):
            text = readme_from_zip(get(a["url"], "application/octet-stream"))
            if text:
                return text
    try:
        return get(f"https://raw.githubusercontent.com/{REPO}/{rel['tag_name']}/README.md").decode("utf-8", "replace")
    except Exception:
        return None


def asset_sig(rel):
    """Identity of the release's first .zip (id, last update, size). Same value = same file."""
    for a in rel.get("assets", []):
        if a["name"].lower().endswith(".zip"):
            return f"{a['id']}:{a['updated_at']}:{a['size']}"
    return None


def main():
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    assets = state.setdefault("_assets", {})  # version -> zip identity from the last run
    releases = json.loads(get(f"https://api.github.com/repos/{REPO}/releases?per_page=100"))
    index_path = os.path.join(DOCS, "index.html")
    index = open(index_path, encoding="utf-8").read()
    changed = False

    for rel in sorted(releases, key=lambda r: r["published_at"] or ""):
        if rel["draft"]:
            continue
        ver = re.sub(r"^[vV]", "", rel["tag_name"])
        if not re.fullmatch(r"[0-9A-Za-z.\-]+", ver):
            continue
        sig = asset_sig(rel)
        if sig and ver in state and assets.get(ver) == sig and os.path.isdir(os.path.join(DOCS, ver)):
            continue  # same zip as last run: nothing to download
        text = readme_for(rel)
        if not text:
            print(f"{ver}: no README found, skipped")
            continue
        if sig and assets.get(ver) != sig:
            assets[ver] = sig
            changed = True
        h = hashlib.sha256(text.encode()).hexdigest()
        folder = os.path.join(DOCS, ver)
        content = os.path.join(folder, "content.md")

        if os.path.isdir(folder) and ver not in state:
            state[ver] = h  # pre-existing folder: record, don't overwrite
            changed = True
            print(f"{ver}: existing folder, recorded")
            continue
        if state.get(ver) == h:
            continue

        new = not os.path.isdir(folder)
        os.makedirs(folder, exist_ok=True)
        open(content, "w", encoding="utf-8", newline="\n").write(text)
        if new:
            page = open(TEMPLATE, encoding="utf-8").read().replace("v2.0.1", f"v{ver}")
            open(os.path.join(folder, "index.html"), "w", encoding="utf-8", newline="\n").write(page)
            desc = (rel.get("name") or f"Release {rel['tag_name']}").replace("<", "&lt;")
            # the marker sits at the top of the list; the new item goes right below it (newest first)
            item = (f'{MARKER}\n            <li>\n                <a href="./{ver}/">\n'
                    f'                    <strong>v{ver}</strong>\n'
                    f'                    <small>{desc}</small>\n'
                    f'                </a>\n            </li>')
            index = index.replace(MARKER, item, 1)
            index = re.sub(r'<a href="\./[^"]*/" id="latest-docs">[^<]*</a>',
                           f'<a href="./{ver}/" id="latest-docs">v{ver} documentation</a>', index)
        state[ver] = h
        changed = True
        print(f"{ver}: {'created' if new else 'updated'}")

    if changed:
        open(index_path, "w", encoding="utf-8", newline="\n").write(index)
        json.dump(state, open(STATE, "w"), indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
