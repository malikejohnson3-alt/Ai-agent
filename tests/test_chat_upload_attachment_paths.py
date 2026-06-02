"""Regression coverage for WebUI chat upload path handoff."""
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MESSAGES_JS = ROOT / "static" / "messages.js"
UPLOAD_PY = ROOT / "api" / "upload.py"
UI_JS = ROOT / "static" / "ui.js"
STREAMING_PY = ROOT / "api" / "streaming.py"
ROUTES_PY = ROOT / "api" / "routes.py"


def test_image_uploads_use_server_path_in_attached_files_context():
    """The agent text context must include real uploaded paths for images.

    /api/upload returns an absolute attachment path. The browser also sends the
    structured attachment payload to /api/chat/start, but text/tool-mode agents
    still rely on the literal ``[Attached files: ...]`` suffix. Images must not
    be downgraded to bare filenames there, otherwise tools like vision_analyze
    cannot open the uploaded file immediately.
    """
    src = MESSAGES_JS.read_text(encoding="utf-8")

    assert "uploadedPaths=uploaded.map(u=>u&&u.is_image?" not in src
    assert "uploadedPaths=uploadedAttachments.map(u=>u&&typeof u==='object'&&u.path?u.path" in src


def test_optimistic_upload_message_preserves_structured_attachment_metadata():
    """Live/inflight UI must keep the upload object, not just the basename."""
    src = MESSAGES_JS.read_text(encoding="utf-8")

    assert "const uploadedAttachments=uploaded.map" in src
    assert "attachments:uploaded.length?uploadedAttachments:undefined" in src
    assert "saveInflightState(activeSid,{streamId:null,messages:INFLIGHT[activeSid].messages,uploaded:uploadedAttachments" in src
    assert "attachLiveStream(activeSid, streamId, uploadedAttachments)" in src


def test_message_attachment_renderer_uses_stored_upload_path_for_raw_url():
    """Reloaded attachments should render from stored path while showing basename."""
    src = UI_JS.read_text(encoding="utf-8")

    assert "function _attachmentDisplayName(att)" in src
    assert "function _attachmentPathForUrl(att, content='', displayName='')" in src
    assert "att.path||att.filename||att.name" in src
    assert "const fileUrl=_attachmentFileUrl(_attachSid,f,content,fname);" in src


def test_message_attachment_renderer_recovers_legacy_attached_files_marker_paths():
    """Existing sessions with basename attachments can recover hidden absolute paths."""
    src = UI_JS.read_text(encoding="utf-8")

    assert "function _attachedFilesMarkerPaths(content)" in src
    assert "match(/\\n\\n\\[Attached files: ([^\\]]+)\\]\\s*$/)" in src
    assert "const byName=markerPaths.find" in src


def test_completed_stream_preserves_attachment_paths_for_reload_display():
    """The final server write must not downgrade upload metadata to strings."""
    src = STREAMING_PY.read_text(encoding="utf-8")

    assert "def _display_attachment(att)" in src
    assert "display['path'] = path" in src
    assert "_display_attachment(a)" in src


def test_file_raw_allows_session_referenced_absolute_attachment_path(tmp_path, monkeypatch):
    """Absolute attachment paths are allowed only when saved on this session."""
    monkeypatch.setenv("HERMES_WEBUI_ATTACHMENT_DIR", str(tmp_path / "attachments"))

    from api.models import Session
    from api.routes import _file_raw_target
    from api.upload import _session_attachment_dir

    sid = f"att{uuid.uuid4().hex[:10]}"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = _session_attachment_dir("origin-session") / "screenshot.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"png")

    session = Session(
        session_id=sid,
        workspace=str(workspace),
        messages=[
            {
                "role": "user",
                "content": f"See this\n\n[Attached files: {target}]",
                "attachments": [{"name": target.name, "path": str(target), "mime": "image/png"}],
            }
        ],
    )
    session.save()

    assert _file_raw_target(session, sid, str(target)) == target

    unrelated_sid = f"att{uuid.uuid4().hex[:10]}"
    unrelated = Session(session_id=unrelated_sid, workspace=str(workspace), messages=[])
    unrelated.save()

    assert _file_raw_target(unrelated, unrelated_sid, str(target)) is None


def test_file_raw_recovers_legacy_attached_files_marker_path(tmp_path, monkeypatch):
    """Legacy messages may only have basename attachments plus a hidden path marker."""
    monkeypatch.setenv("HERMES_WEBUI_ATTACHMENT_DIR", str(tmp_path / "attachments"))

    from api.models import Session
    from api.routes import _file_raw_target
    from api.upload import _session_attachment_dir

    sid = f"att{uuid.uuid4().hex[:10]}"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = _session_attachment_dir("parent-session") / "screenshot.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"png")

    session = Session(
        session_id=sid,
        workspace=str(workspace),
        messages=[
            {
                "role": "user",
                "content": f"See this\n\n[Attached files: {target}]",
                "attachments": [target.name],
            }
        ],
    )
    session.save()

    assert _file_raw_target(session, sid, str(target)) == target


def test_attached_files_context_is_hidden_from_user_message_display():
    """Persist full attachment paths for the agent without showing them in chat."""
    ui_src = UI_JS.read_text(encoding="utf-8")

    assert "function _stripAttachedFilesMarkerForDisplay" in ui_src
    assert "_stripAttachedFilesMarkerForDisplay(_stripWorkspaceDisplayPrefix(content))" in ui_src
    assert "dataset.rawText=String(displayContent).trim()" in ui_src


def test_attached_files_context_is_hidden_from_sidebar_titles():
    """Sidebar rows should not expose absolute uploaded image paths in titles."""
    sessions_src = (ROOT / "static" / "sessions.js").read_text(encoding="utf-8")

    assert "function _stripAttachedFilesMarker" in sessions_src
    assert "? _stripAttachedFilesMarker" in sessions_src
    assert "replace(/\\n\\n\\[Attached files: [^\\]]+\\]$/" in sessions_src


def test_server_provisional_titles_strip_attached_files_context():
    """Server-generated provisional titles must not include the path suffix."""
    from api.models import title_from

    title = title_from([
        {
            "role": "user",
            "content": "why is llm wiki not working?\n\n[Attached files: /tmp/private/Screenshot.png]",
        }
    ])

    assert title == "why is llm wiki not working?"
    assert "Attached files" not in title
    assert "/tmp/private" not in title


def test_duplicate_upload_response_reports_actual_stored_filename(tmp_path, monkeypatch):
    """Duplicate upload names should report the suffixed stored basename."""
    monkeypatch.setenv("HERMES_WEBUI_ATTACHMENT_DIR", str(tmp_path))

    from api.upload import _sanitize_upload_name, _upload_destination

    safe_name = _sanitize_upload_name("photo.png")
    first = _upload_destination("session-a", safe_name)
    first.write_bytes(b"first")
    second = _upload_destination("session-a", safe_name)

    assert first.name == "photo.png"
    assert second.name == "photo-1.png"

    src = UPLOAD_PY.read_text(encoding="utf-8")
    handle_body = src[src.index("def handle_upload"):src.index("def extract_archive", src.index("def handle_upload"))]
    assert "'filename': dest.name" in handle_body
    assert "'filename': safe_name" not in handle_body
