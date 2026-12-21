"""Small loopback-only CLI for handing an agent-created manuscript to Studio."""
import argparse
import base64
import json
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class StudioClient:
    def __init__(self, port):
        if not 1 <= port <= 65535:
            raise ValueError("포트는 1~65535입니다.")
        self.origin = f"http://127.0.0.1:{port}"
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def request(self, path, body=None):
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = Request(self.origin + path, data=data,
                      headers={"Content-Type": "application/json", "Origin": self.origin})
        with self.opener.open(req, timeout=125) as response:
            data = response.read(2097153)
        if len(data) > 2097152:
            raise ValueError("스튜디오 응답 크기가 너무 큽니다.")
        return json.loads(data)

    def editor_url(self, kind, name):
        return self.origin + "/editor?" + urlencode({"project": f"{kind}:{name}"})

    def list_projects(self):
        return {"reels": self.request("/api/reels")["examples"],
                "cards": [c["slug"] for c in self.request("/api/cards")]}

    def read_project(self, kind, name):
        collection = {"reel":"reels", "card":"cards"}[kind]
        name = slug(name)
        raw = self.request(f"/api/{collection}/{name}/manuscript")
        return {"document": json.loads(raw["text"]), "revision": raw["revision"],
                "editor": self.editor_url(kind, name)}

    def create_project(self, kind, name, doc):
        name = slug(name)
        out = self.request("/api/projects/new", {"kind":kind, "name":name, "doc":doc})
        return {**out, "editor":self.editor_url(kind,name)}

    def edit_project(self, kind, name, revision, edits, job_id=None, job_digest=None):
        name = slug(name)
        body = {"kind":kind, "name":name, "revision":revision, "edits":edits}
        if job_id is not None:
            body["job_id"] = job_id
            body["job_digest"] = job_digest
        out = self.request("/api/tools/apply-edits", body)
        return {**out, "editor":self.editor_url(kind,name)}

    def job_result(self, job_id):
        """Ledger lookup: did this job_id already apply? (lost-response recovery)"""
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", job_id):
            raise ValueError("job_id 형식이 잘못됐습니다.")
        try:
            return self.request("/api/tools/job-result?" + urlencode({"job_id": job_id}))
        except HTTPError as e:
            if e.code == 404:
                return {"job_id": job_id, "job_status": "unknown"}
            raise

    def import_image(self, data_base64):
        return self.request("/api/tools/import-image", {"data":data_base64})

    def validate_project(self, name):
        return self.request("/api/reels/validate", {"example":slug(name)})

    def render_project(self, name):
        out = self.request("/api/reels/render", {"composition":slug(name)})
        return out

    def job_status(self, job_id):
        job = next((j for j in self.request("/api/jobs") if str(j["id"]) == job_id), None)
        if job is None:
            raise ValueError("작업을 찾을 수 없습니다.")
        if job.get("status") == "done" and job.get("output"):
            job["output"] = self.origin + job["output"]
        return job


def slug(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,59}", value):
        raise argparse.ArgumentTypeError("이름에는 영문, 숫자, 하이픈, 밑줄만 사용할 수 있습니다.")
    return value


def document(path, kind):
    with Path(path).open("rb") as f:
        data = f.read(1048577)
    if len(data) > 1048576:
        raise ValueError("원고 JSON은 1MB 이하여야 합니다.")
    doc = json.loads(data)
    key = "scenes" if kind == "reel" else "slides"
    items = doc.get(key) if isinstance(doc, dict) else None
    if not isinstance(items, list) or not items or not all(isinstance(x, dict) for x in items):
        raise ValueError(f"{key}에 편집할 장면 또는 페이지가 필요합니다.")
    return doc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8770)
    command = parser.add_subparsers(dest="command", required=True)
    command.add_parser("list", help="list local editable projects")
    for action in ("read", "create"):
        p = command.add_parser(action)
        p.add_argument("kind", choices=("reel", "card"))
        p.add_argument("name", type=slug)
        if action == "create":
            p.add_argument("manuscript", help="explicit local manuscript JSON file")
    p = command.add_parser("validate", help="run the reel manuscript gate")
    p.add_argument("name", type=slug)
    p = command.add_parser("render")
    p.add_argument("name", type=slug)
    p = command.add_parser("status")
    p.add_argument("job_id")
    p = command.add_parser("import-image")
    p.add_argument("file", help="explicit local PNG/JPEG file")
    p = command.add_parser("edit")
    p.add_argument("kind", choices=("reel","card"))
    p.add_argument("name", type=slug)
    p.add_argument("revision")
    p.add_argument("edits", help="local JSON file containing a list of edits")
    args = parser.parse_args(argv)
    try:
        studio = StudioClient(args.port)
        if args.command == "list":
            out = studio.list_projects()
        elif args.command == "read":
            out = studio.read_project(args.kind, args.name)
        elif args.command == "create":
            out = studio.create_project(args.kind,args.name,document(args.manuscript,args.kind))
        elif args.command == "validate":
            out = studio.validate_project(args.name)
        elif args.command == "render":
            out = studio.render_project(args.name)
        elif args.command == "status":
            out = studio.job_status(args.job_id)
        elif args.command == "import-image":
            with Path(args.file).open("rb") as image:
                data = image.read(8 * 1024 * 1024 + 1)
            if len(data) > 8 * 1024 * 1024:
                raise ValueError("이미지 파일은 8MiB 이하여야 합니다.")
            out = studio.import_image(base64.b64encode(data).decode("ascii"))
        else:
            with Path(args.edits).open("rb") as edits:
                data = edits.read(65537)
            if len(data) > 65536:
                raise ValueError("편집 목록은 64KiB 이하여야 합니다.")
            out = studio.edit_project(args.kind,args.name,args.revision,json.loads(data))
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out.get("ok", True) else 2
    except HTTPError as e:
        with e:
            print(f"스튜디오 작업 실패: HTTP {e.code} {e.read(4096).decode('utf-8', 'replace')}", file=sys.stderr)
        return 1
    except (OSError, URLError, ValueError, KeyError, argparse.ArgumentTypeError) as e:
        print(f"스튜디오 작업 실패: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
