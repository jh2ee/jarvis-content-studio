"""Run the local Jarvis Studio editing tools over MCP stdio."""
import argparse
from typing import Any, Literal
from urllib.error import HTTPError

from mcp.server.fastmcp import FastMCP
from .studioctl import StudioClient

Kind = Literal["card", "reel"]


def make_server(port: int) -> FastMCP:
    mcp = FastMCP("Jarvis Studio", instructions=(
        "Tools act only on the local Jarvis workspace. Read before editing and "
        "pass its revision. On conflict read again and review, do not retry blindly. "
        "No publishing, shell execution or credential access."
    ))
    client = StudioClient(port)

    def safe(call, *args):
        try:
            return call(*args)
        except HTTPError as e:
            status = e.code
            try:
                import json
                reason = json.loads(e.read(4096)).get("error", "요청 오류")
            except (ValueError, AttributeError):
                reason = "요청 오류"
            finally:
                e.close()
            raise ValueError(f"Studio {status}: {reason}") from None
        except OSError:
            raise ValueError("로컬 Studio 서버를 먼저 실행하세요.") from None

    @mcp.tool()
    def list_projects() -> dict[str, Any]:
        """List editable local card and reel projects."""
        return safe(client.list_projects)

    @mcp.tool()
    def read_project(kind: Kind, name: str) -> dict[str, Any]:
        """Return the project document, current revision and editor URL."""
        return safe(client.read_project, kind, name)

    @mcp.tool()
    def create_project(kind: Kind, name: str, document: dict[str, Any]) -> dict[str, Any]:
        """Create a named editable draft from a Studio manuscript. Never overwrites."""
        return safe(client.create_project, kind, name, document)

    @mcp.tool()
    def edit_project(kind: Kind, name: str, revision: str, edits: list[dict[str, Any]]) -> dict[str, Any]:
        """Atomically apply 1–30 edits. Field edits have a zero-based index. Structural
        edits: {"op":"add","index":1,"item":{...}} (index optional = append; reel item is
        caption/dur/transition, card item is headline/body/type), {"op":"delete","index":1},
        {"op":"move","from":2,"to":0}, {"op":"duplicate","index":1} (copies drop voice/word
        alignment and visual-inspection proof). Card: headline, body,
        or asset_id + asset_kind generated + asset_rights + asset_tags (content tags).
        Reel: caption, dur, transition, or asset_id + asset_kind (generated/capture/official/stock)
        + asset_rights. Only supply usage rights you can confirm. Does not publish."""
        return safe(client.edit_project, kind, name, revision, edits)

    @mcp.tool()
    def import_image(data_base64: str) -> dict[str, Any]:
        """Import explicit PNG/JPEG bytes (base64, up to 8 MiB) into local Studio assets.
        Returns asset_id. No fetches, local-path reads or changes to a project."""
        return safe(client.import_image, data_base64)

    @mcp.tool()
    def validate_project(name: str) -> dict[str, Any]:
        """Run source, media and CTA gates on a saved reel."""
        return safe(client.validate_project, name)

    @mcp.tool()
    def render_project(name: str) -> dict[str, Any]:
        """Queue a validated saved reel snapshot for local MP4 output. Does not publish."""
        return safe(client.render_project, name)

    @mcp.tool()
    def job_status(job_id: str) -> dict[str, Any]:
        """Check a render job; output is present only when the job finishes successfully."""
        return safe(client.job_status, job_id)

    return mcp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8770, type=int)
    args = parser.parse_args()
    make_server(args.port).run(transport="stdio")


if __name__ == "__main__":
    main()
