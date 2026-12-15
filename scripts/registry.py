#!/usr/bin/env python3
"""Check, pin and serve the Habakkuk skills directory.

    python3 scripts/registry.py check    validate index.json and every package
    python3 scripts/registry.py pin      point entries at the newest commit of their folder
    python3 scripts/registry.py serve    serve the index on localhost, to try installs

Run it from the root of the repository. It needs Python 3.9 or newer and git,
and nothing else from PyPI. `check` and `serve` also need the `habakkuk`
program: the checks that matter (the tree hash and the security scan) are run
by Habakkuk itself, so the directory can never disagree with what an install
would do.

The index is the registry format Habakkuk reads (docs/tools/plugins.md in the
Habakkuk repository). This file adds no fields of its own to it, except
`author`, which Habakkuk ignores and the website shows. The directory is
stricter than the format in one way: every source is a GitHub repository or
folder at a full commit, ending in the entry's name, so the website can link
each listing to the exact files a person read.
"""

from __future__ import annotations

import argparse
import hashlib
import http.server
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading

# The GitHub repository this directory is published from. Entries whose
# source points here are packages kept in this repository.
REPO = os.environ.get("HABAKKUK_SKILLS_REPO", "habakkuk-ai/habakkuk-skills")

# kind -> the file that marks a folder as a package of that kind.
KINDS = {"skills": "SKILL.md", "plugins": "habakkuk-plugin.yaml"}

ENTRY_KEYS = {"name", "description", "source", "sha256", "version", "tags", "author"}
REQUIRED_KEYS = ("name", "description", "source", "sha256", "author")

RE_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
RE_TAG = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
RE_SHA256 = re.compile(r"^[0-9a-f]{64}$")
RE_GITHUB = re.compile(
    r"^github:([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100})((?:/[^@\s]+)?)@([0-9a-f]{40})$"
)
MAX_DESCRIPTION = 200
MAX_TAGS = 6


class Report:
    """Collects what the check found and prints it as it goes."""

    def __init__(self) -> None:
        self.errors = 0
        self.warnings = 0
        self.actions = os.environ.get("GITHUB_ACTIONS") == "true"

    def error(self, where: str, message: str) -> None:
        self.errors += 1
        self._say("error", where, message)

    def warn(self, where: str, message: str) -> None:
        self.warnings += 1
        self._say("warning", where, message)

    def ok(self, where: str, message: str) -> None:
        print(f"  ok       {where}: {message}")

    def note(self, where: str, message: str) -> None:
        print(f"  note     {where}: {message}")

    def _say(self, level: str, where: str, message: str) -> None:
        print(f"  {level:<8} {where}: {message}")
        if self.actions:
            # One line per annotation; GitHub shows these on the pull request.
            flat = message.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
            print(f"::{level} title={where}::{flat}")


# --- the index ---------------------------------------------------------------


def no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"key {key!r} appears twice")
        out[key] = value
    return out


def load_index(root: str) -> dict:
    with open(os.path.join(root, "index.json"), encoding="utf-8") as f:
        return json.load(f, object_pairs_hook=no_duplicate_keys)


def parse_source(source: str):
    """Returns ("github", owner, repo, path, commit), else None.

    The directory lists only GitHub sources at a full commit. Habakkuk itself
    also installs a registry entry from an https archive with a hash, but the
    website links every listing to the exact files a person read, and only a
    commit on GitHub can be linked to and read in a browser.
    """
    m = RE_GITHUB.match(source)
    if m:
        return ("github", m[1], m[2], m[3].strip("/"), m[4])
    return None


def in_repo(parsed) -> bool:
    return bool(parsed) and parsed[0] == "github" and f"{parsed[1]}/{parsed[2]}".lower() == REPO.lower()


def check_index(index, report: Report) -> list[tuple[str, dict]]:
    """Checks the shape of the index. Returns the entries worth installing."""
    good: list[tuple[str, dict]] = []
    if not isinstance(index, dict):
        report.error("index.json", "must be a JSON object")
        return good
    if index.get("version") != 1:
        report.error("index.json", '"version" must be 1')
    for key in index:
        if key not in ("version", "skills", "plugins"):
            report.error("index.json", f"unknown key {key!r}; the index has only version, skills and plugins")
    for kind in KINDS:
        entries = index.get(kind, [])
        if not isinstance(entries, list):
            report.error("index.json", f'"{kind}" must be a list')
            continue
        names = [e.get("name") for e in entries if isinstance(e, dict)]
        if names != sorted(names, key=str):
            report.error("index.json", f'"{kind}" must be sorted by name')
        seen = set()
        for i, entry in enumerate(entries):
            where = f"index.json {kind}[{i}]"
            if not isinstance(entry, dict):
                report.error(where, "must be an object")
                continue
            name = entry.get("name")
            if isinstance(name, str) and name:
                where = f"index.json {kind}/{name}"
            before = report.errors
            check_entry(kind, entry, where, report)
            if name in seen:
                report.error(where, "this name is listed twice")
            seen.add(name)
            if report.errors == before:
                good.append((kind, entry))
    return good


def check_entry(kind: str, entry: dict, where: str, report: Report) -> None:
    for key in entry:
        if key not in ENTRY_KEYS:
            report.error(where, f"unknown key {key!r}")
    for key in REQUIRED_KEYS:
        if not isinstance(entry.get(key), str) or not entry[key].strip():
            report.error(where, f'"{key}" is required')
    name = entry.get("name")
    if isinstance(name, str) and not RE_NAME.match(name):
        report.error(where, "name must be lower-case letters, digits and hyphens, at most 64 characters")
    description = entry.get("description")
    if isinstance(description, str):
        if "\n" in description:
            report.error(where, "description must be one line")
        if len(description) > MAX_DESCRIPTION:
            report.error(where, f"description is {len(description)} characters; keep it to {MAX_DESCRIPTION}")
    sha = entry.get("sha256")
    if isinstance(sha, str) and not RE_SHA256.match(sha):
        report.error(where, "sha256 must be 64 lower-case hex characters (the tree hash an install prints)")
    if "version" in entry and (not isinstance(entry["version"], str) or not entry["version"].strip()):
        report.error(where, "version must be a non-empty string when present")
    tags = entry.get("tags", [])
    if not isinstance(tags, list) or any(not isinstance(t, str) or not RE_TAG.match(t) for t in tags):
        report.error(where, "tags must be a list of lower-case words (letters, digits, hyphens)")
    elif len(tags) > MAX_TAGS:
        report.error(where, f"at most {MAX_TAGS} tags")
    source = entry.get("source")
    if isinstance(source, str) and source.strip():
        parsed = parse_source(source)
        if parsed is None:
            report.error(where, "source must be github:owner/repo[/path]@<full 40-character commit>")
        elif in_repo(parsed) and isinstance(name, str) and parsed[3] != f"{kind}/{name}":
            report.error(where, f"a package kept in this repository must be at {kind}/{name}, not {parsed[3] or '/'}")
        elif isinstance(name, str) and (parsed[3] or parsed[2]).split("/")[-1] != name:
            report.error(
                where,
                f"the source must end in a folder (or be a repository) named {name}, "
                f"not {(parsed[3] or parsed[2]).split('/')[-1]}",
            )


# --- packages kept in this repository ----------------------------------------


def frontmatter(text: str):
    """The top-level `key: value` lines of a SKILL.md's frontmatter, or None."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for end in range(1, len(lines)):
        if lines[end].strip() == "---":
            break
    else:
        return None
    meta = {}
    for line in lines[1:end]:
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            value = m[2].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            meta[m[1]] = value
    return meta


def local_packages(root: str) -> list[tuple[str, str]]:
    out = []
    for kind in KINDS:
        base = os.path.join(root, kind)
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            if os.path.isdir(os.path.join(base, name)) and not name.startswith("."):
                out.append((kind, name))
    return out


def check_folder(root: str, kind: str, name: str, report: Report) -> bool:
    where = f"{kind}/{name}"
    before = report.errors
    if not RE_NAME.match(name):
        report.error(where, "folder name must be lower-case letters, digits and hyphens, at most 64 characters")
    marker = os.path.join(root, kind, name, KINDS[kind])
    if not os.path.isfile(marker):
        report.error(where, f"no {KINDS[kind]} in the folder")
        return False
    if kind == "skills":
        with open(marker, encoding="utf-8") as f:
            meta = frontmatter(f.read())
        if meta is None:
            report.error(where, "SKILL.md must start with frontmatter between two --- lines")
        else:
            if meta.get("name") != name:
                report.error(where, f"frontmatter name is {meta.get('name')!r}; it must match the folder name")
            description = meta.get("description", "")
            if not description or description in (">", "|", ">-", "|-"):
                report.error(where, "frontmatter needs a description on one line")
            elif len(description) > 1024:
                report.error(where, "frontmatter description is over 1024 characters")
    return report.errors == before


def git(root: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", root, *args], capture_output=True)


def materialize(root: str, commit: str, rel: str, dest: str) -> str:
    """Unpacks the folder rel as it was at commit into dest; returns its path."""
    p = git(root, "archive", "--format=tar", commit, "--", rel)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode(errors="replace").strip() or "git archive failed")
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(dest, filter="data")
        else:
            tar.extractall(dest)
    return os.path.join(dest, *rel.split("/"))


def tree_hash(folder: str) -> str:
    """Habakkuk's tree hash (hub.TreeHash): for every regular file, walking each
    folder's entries in byte order of their names, the slash path, a NUL, the
    size, a NUL, then the bytes. Folders, symlinks and .git are left out."""
    h = hashlib.sha256()

    def walk(path: str, rel: str) -> None:
        for name in sorted(os.listdir(path), key=os.fsencode):
            full = os.path.join(path, name)
            sub = f"{rel}/{name}" if rel else name
            if os.path.islink(full):
                continue
            if os.path.isdir(full):
                if name != ".git":
                    walk(full, sub)
            elif os.path.isfile(full):
                h.update(f"{sub}\0{os.path.getsize(full)}\0".encode())
                with open(full, "rb") as f:
                    for block in iter(lambda: f.read(1 << 16), b""):
                        h.update(block)

    walk(folder, "")
    return h.hexdigest()


# --- running Habakkuk ---------------------------------------------------------


def find_habakkuk(explicit) -> str | None:
    for candidate in (explicit, os.environ.get("HABAKKUK_BIN"), "habakkuk", "hk"):
        if candidate:
            found = shutil.which(candidate) or (candidate if os.path.isfile(candidate) else None)
            if found:
                return os.path.abspath(found)
    return None


def new_home(work: str, registry_url: str | None) -> str:
    """A throwaway Habakkuk home whose only registry is ours."""
    home = tempfile.mkdtemp(prefix="home-", dir=work)
    lines = [
        "version: 1",
        "providers:",
        "  none: {type: anthropic, keys_env: [REGISTRY_CHECK_HAS_NO_KEY]}",
        "agents:",
        "  checker: {model: none/none}",
        "skills:",
        '  default_registry: "off"',
    ]
    if registry_url:
        lines += ["  registries:", f'    - {{name: check, url: "{registry_url}"}}']
    with open(os.path.join(home, "config.yaml"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return home


def install(binary: str, work: str, registry_url: str | None, kind: str, source: str):
    """Installs source into a fresh home the way a user would.

    Returns (verdict, findings, output, locked): verdict is "clean", "flagged"
    (findings a user would have to accept with -y) or "refused"; locked is the
    lock file's packages.
    """
    env = {**os.environ, "NO_COLOR": "1"}
    last = ""
    for verdict, extra in (("clean", []), ("flagged", ["-y"])):
        home = new_home(work, registry_url)
        env["HABAKKUK_HOME"] = home
        p = subprocess.run(
            [binary, kind, "install", *extra, source], env=env, capture_output=True, text=True, timeout=600
        )
        last = (p.stdout + p.stderr).strip()
        if p.returncode == 0:
            findings = [line.strip()[2:] for line in last.splitlines() if line.strip().startswith("! ")]
            try:
                with open(os.path.join(home, kind, ".lock.json"), encoding="utf-8") as f:
                    locked = json.load(f).get("packages", {})
            except OSError:
                locked = {}
            return verdict, findings, last, locked
        if "security scan" not in last:
            break  # not a scan finding: -y would not change the answer
    return "refused", [], last, {}


class LocalRegistry:
    """A registry on this machine: the index at /index.json and, beside it,
    an archive of every package kept in this repository. Habakkuk accepts a
    plain http source only from a registry that is itself on localhost."""

    def __init__(self, port: int = 0) -> None:
        routes: dict[str, bytes] = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 (the name http.server wants)
                body = routes.get(self.path.split("?")[0])
                if body is None:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json" if self.path.endswith(".json") else "application/gzip")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.routes = routes
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.url = self.base + "/index.json"

    def start(self) -> "LocalRegistry":
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def localized(root: str, index: dict, registry: LocalRegistry, report: Report | None, skip_remote: bool = False) -> dict:
    """A copy of the index in which every package kept in this repository is
    served by the local registry as an archive of its folder at its pinned
    commit, taken from the local git history, so it installs before that
    commit is on GitHub. The entry keeps its sha256, so Habakkuk still
    checks the files against the hash. Other sources are left as they are."""
    out = {"version": index.get("version", 1)}
    for kind in KINDS:
        out[kind] = []
        for entry in index.get(kind, []):
            if not isinstance(entry, dict) or not isinstance(entry.get("source"), str):
                continue
            parsed = parse_source(entry["source"])
            copy = dict(entry)
            if in_repo(parsed):
                commit, rel, name = parsed[4], parsed[3], entry.get("name")
                p = git(root, "archive", "--format=tar.gz", f"--prefix={name}/", f"{commit}:{rel}")
                if p.returncode != 0:
                    if report:
                        why = p.stderr.decode(errors="replace").strip() or "git archive failed"
                        report.error(
                            f"index.json {kind}/{name}",
                            f"commit {commit[:12]} does not hold {rel} in this checkout ({why}); "
                            "fetch the full history, or pin again",
                        )
                    continue
                route = f"/pkg/{kind}/{name}.tar.gz"
                registry.routes[route] = p.stdout
                copy["source"] = registry.base + route
            elif skip_remote:
                continue
            out[kind].append(copy)
    return out


# --- commands -----------------------------------------------------------------


def cmd_check(args) -> int:
    root = os.path.abspath(args.root)
    report = Report()
    print("index.json")
    try:
        index = load_index(root)
    except (OSError, ValueError) as e:
        report.error("index.json", f"does not parse: {e}")
        return 1
    entries = check_index(index, report)
    listed = {
        (kind, e.get("name"))
        for kind in KINDS
        for e in (index.get(kind) if isinstance(index, dict) and isinstance(index.get(kind), list) else [])
        if isinstance(e, dict)
    }
    if not report.errors:
        report.ok("index.json", f"{len(entries)} entries, well formed")

    print("packages in this repository")
    folders = [(k, n) for k, n in local_packages(root) if check_folder(root, k, n, report)]
    for kind, name in folders:
        if (kind, name) not in listed:
            report.note(f"{kind}/{name}", "not in index.json yet; a maintainer lists it with `registry.py pin`")
    for kind, entry in entries:
        if in_repo(parse_source(entry["source"])) and (kind, entry["name"]) not in set(local_packages(root)):
            report.error(f"index.json {kind}/{entry['name']}", f"points at {kind}/{entry['name']}, which is not in the repository")

    binary = None if args.no_engine else find_habakkuk(args.habakkuk)
    if args.no_engine:
        report.note("habakkuk", "skipped (--no-engine): tree hashes and the security scan were NOT checked")
    elif binary is None:
        report.error("habakkuk", "program not found; pass --habakkuk PATH, set HABAKKUK_BIN, or use --no-engine")
    if binary is None:
        return finish(report)

    with tempfile.TemporaryDirectory(prefix="registry-check-") as work:
        # Every folder, as it is in the checkout: does it install and scan clean?
        for kind, name in folders:
            where = f"{kind}/{name}"
            verdict, findings, output, locked = install(binary, work, None, kind, os.path.join(root, kind, name))
            judge(report, where, name, None, verdict, findings, output, locked)

        # Every entry, by registry name, exactly as a user would install it.
        print("installs by registry name")
        registry = LocalRegistry()
        served = localized(root, index, registry, report, skip_remote=args.offline)
        registry.routes["/index.json"] = json.dumps(served).encode()
        registry.start()
        try:
            for kind, entry in entries:
                name, where = entry["name"], f"index.json {kind}/{entry['name']}"
                parsed = parse_source(entry["source"])
                if in_repo(parsed):
                    if not any(e["name"] == name for e in served[kind]):
                        continue  # already reported by localized()
                    if git(root, "merge-base", "--is-ancestor", parsed[4], "HEAD").returncode != 0:
                        report.error(where, f"commit {parsed[4][:12]} is not in this branch's history; pin again after merging")
                        continue
                    if git(root, "diff", "--quiet", parsed[4], "HEAD", "--", parsed[3]).returncode != 0:
                        report.note(where, f"{parsed[3]} has changed since the pinned commit; `registry.py pin` publishes the change")
                elif args.offline:
                    report.note(where, "skipped (--offline): its source is on the network")
                    continue
                verdict, findings, output, locked = install(binary, work, registry.url, kind, f"registry:check/{name}")
                judge(report, where, name, entry["sha256"], verdict, findings, output, locked)
        finally:
            registry.stop()
    return finish(report)


def judge(report: Report, where: str, name: str, want_sha, verdict: str, findings, output: str, locked: dict) -> None:
    if verdict == "refused":
        report.error(where, "Habakkuk refused to install it:\n" + output)
        return
    if list(locked) != [name]:
        report.error(where, f"installs as {', '.join(locked) or 'nothing'}; the package must declare the name {name!r}")
        return
    got = locked[name].get("sha256", "")
    if want_sha is not None and got != want_sha:
        report.error(where, f"sha256 is {got}, the index says {want_sha}")
        return
    if verdict == "flagged":
        report.warn(
            where,
            "the security scan has findings a user must accept with -y; a maintainer has to read them:\n"
            + "\n".join(findings),
        )
        return
    report.ok(where, f"installs and scans clean, sha256 {got}")


def finish(report: Report) -> int:
    print(f"{report.errors} error(s), {report.warnings} warning(s)")
    return 1 if report.errors else 0


def cmd_pin(args) -> int:
    root = os.path.abspath(args.root)
    index = load_index(root)
    wanted = set(args.names)
    known = set(local_packages(root))
    for name in wanted:
        if not any(n == name for _, n in known):
            print(f"pin: no folder named {name} under skills/ or plugins/", file=sys.stderr)
            return 1
    changed = 0
    with tempfile.TemporaryDirectory(prefix="registry-pin-") as work:
        for kind, name in sorted(known):
            if wanted and name not in wanted:
                continue
            rel = f"{kind}/{name}"
            if git(root, "status", "--porcelain", "--", rel).stdout.strip():
                print(f"pin: {rel} has changes that are not committed; commit them first", file=sys.stderr)
                return 1
            commit = git(root, "log", "-1", "--format=%H", "--", rel).stdout.decode().strip()
            if not commit:
                print(f"pin: {rel} is not committed yet", file=sys.stderr)
                return 1
            folder = materialize(root, commit, rel, tempfile.mkdtemp(dir=work))
            source, sha = f"github:{REPO}/{rel}@{commit}", tree_hash(folder)
            entries = index.setdefault(kind, [])
            entry = next((e for e in entries if e.get("name") == name), None)
            if entry is None:
                if not args.author:
                    print(f"pin: {rel} is new; pass --author NAME (and --tags a,b) to list it", file=sys.stderr)
                    return 1
                description = ""
                if kind == "skills":
                    with open(os.path.join(folder, "SKILL.md"), encoding="utf-8") as f:
                        description = (frontmatter(f.read()) or {}).get("description", "")
                entry = {"name": name, "description": description[:MAX_DESCRIPTION], "author": args.author}
                if args.tags:
                    entry["tags"] = [t.strip() for t in args.tags.split(",") if t.strip()]
                entries.append(entry)
                if len(description) > MAX_DESCRIPTION:
                    print(f"pin: {rel}: shorten the description in index.json (it was cut at {MAX_DESCRIPTION} characters)")
            if entry.get("source") != source or entry.get("sha256") != sha:
                entry["source"], entry["sha256"] = source, sha
                changed += 1
                print(f"pin: {rel} -> {commit[:12]}  sha256 {sha}")
    order = ["name", "description", "author", "source", "sha256", "version", "tags"]
    for kind in KINDS:
        index[kind] = [
            {k: e[k] for k in order if k in e} | {k: v for k, v in e.items() if k not in order}
            for e in sorted(index.get(kind, []), key=lambda e: str(e.get("name")))
        ]
    index = {"version": index.get("version", 1), "skills": index["skills"], "plugins": index["plugins"]}
    with open(os.path.join(root, "index.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    print(f"pin: {changed} entr{'y' if changed == 1 else 'ies'} changed; commit index.json")
    return 0


def cmd_serve(args) -> int:
    root = os.path.abspath(args.root)
    index = load_index(root)
    report = Report()
    registry = LocalRegistry(args.port)
    served = localized(root, index, registry, report)
    if report.errors:
        registry.server.server_close()
        return 1
    registry.routes["/index.json"] = json.dumps(served, indent=2).encode()
    count = sum(len(served[k]) for k in KINDS)
    print(f"Serving {count} entries at {registry.url}")
    print("Packages kept in this repository are served from the local git history at their pinned commit.")
    print("\nAdd this to config.yaml in a Habakkuk home (or a scratch one, with HABAKKUK_HOME set):\n")
    print(f"skills:\n  registries:\n    - {{name: local, url: \"{registry.url}\"}}\n")
    print("Then: hk skills search invoice    hk skills install invoice-chaser")
    print("Ctrl-C stops the server.")
    try:
        registry.server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        registry.server.server_close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check, pin and serve the Habakkuk skills directory.")
    parser.add_argument("--root", default=".", help="the repository (default: the current folder)")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="validate index.json and every package")
    check.add_argument("--habakkuk", help="path to the habakkuk program (default: HABAKKUK_BIN, then PATH)")
    check.add_argument("--no-engine", action="store_true", help="only check the shape of the files; skips hashes and the scan")
    check.add_argument("--offline", action="store_true", help="skip entries whose source is on the network")
    check.set_defaults(run=cmd_check)

    pin = sub.add_parser("pin", help="point entries at the newest commit of their folder and record the tree hash")
    pin.add_argument("names", nargs="*", help="packages to pin (default: every folder under skills/ and plugins/)")
    pin.add_argument("--author", help="author of a package that is not in the index yet")
    pin.add_argument("--tags", help="comma-separated tags for a package that is not in the index yet")
    pin.set_defaults(run=cmd_pin)

    serve = sub.add_parser("serve", help="serve the index on localhost, to try installs by name")
    serve.add_argument("--port", type=int, default=8787)
    serve.set_defaults(run=cmd_serve)

    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)  # show progress when piped to a log
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
