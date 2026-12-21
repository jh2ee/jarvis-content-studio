"""Small loopback-only CLI for handing an agent-created manuscript to Studio."""
import argparse
import json
from pathlib import Path
import re
import sys
from urllib.error import URLError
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
    args = parser.parse_args(argv)
    try:
        studio = StudioClient(args.port)
        if args.command == "list":
            out = {"reels": studio.request("/api/reels")["examples"],
                   "cards": [c["slug"] for c in studio.request("/api/cards")]}
        elif args.command == "read":
            collection = "reels" if args.kind == "reel" else "cards"
            out = json.loads(studio.request(f"/api/{collection}/{args.name}/manuscript")["text"])
        elif args.command == "create":
            out = studio.request("/api/projects/new", {"kind": args.kind, "name": args.name,
                                                       "doc": document(args.manuscript, args.kind)})
            out["editor"] = studio.origin + "/editor?" + urlencode({"project": f"{args.kind}:{args.name}"})
        else:
            out = studio.request("/api/reels/validate", {"example": args.name})
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out.get("ok", True) else 2
    except (OSError, URLError, ValueError, KeyError) as e:
        print(f"스튜디오 작업 실패: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
