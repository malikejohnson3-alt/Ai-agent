from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MESSAGES_SRC = (ROOT / "static" / "messages.js").read_text()
SESSIONS_SRC = (ROOT / "static" / "sessions.js").read_text()
UI_SRC = (ROOT / "static" / "ui.js").read_text()


def test_reattach_path_uses_replay_when_status_reports_journal():
    reattach_pos = MESSAGES_SRC.index("let replayOnly=replayFromJournal;")
    block = MESSAGES_SRC[reattach_pos : reattach_pos + 1200]

    assert "const replayFromJournal=!!options.replayFromJournal;" in MESSAGES_SRC
    assert "st.replay_available" in block
    assert "replayOnly=true" in block
    assert "if(st.replay_available)" in block
    assert "const replayOptions=hasJournalSnapshotCursor" in MESSAGES_SRC
    assert "replayOnly?_runJournalReplayParams(replayOptions):''" in MESSAGES_SRC
    assert "_clearOwnerInflightState()" in block


def test_session_load_prefers_server_live_replay_over_local_inflight_tail():
    active_pos = SESSIONS_SRC.index("const activeStreamId=S.session.active_stream_id||null;")
    block = SESSIONS_SRC[active_pos : active_pos + 2600]

    assert "hasServerLiveReplay" in block
    assert "S.session.runtime_journal" in block
    assert "Number(S.session.runtime_journal.last_seq||0)>0" in block
    assert "delete INFLIGHT[sid]" in block
    assert "_serverLiveSnapshotInflight(S.session.runtime_journal_snapshot" in SESSIONS_SRC
    assert "journalSnapshot:true" in SESSIONS_SRC
    assert "preserveAllLive:!!INFLIGHT[sid].journalSnapshot" in SESSIONS_SRC
    assert "!hasServerLiveReplay&&!INFLIGHT[sid]" in block.replace(" ", "")
    assert "replayFromJournal:hasServerLiveReplay" in SESSIONS_SRC


def test_journal_snapshot_tool_calls_are_rebased_after_tail_merge():
    helper_pos = SESSIONS_SRC.index("function _journalSnapshotToolCallsForMergedMessages")
    helper_block = SESSIONS_SRC[helper_pos : helper_pos + 900]
    inflight_pos = SESSIONS_SRC.index("S.messages=_mergeInflightTailMessages")
    inflight_block = SESSIONS_SRC[inflight_pos : inflight_pos + 1600]

    assert "map(tc=>({...tc,_journal_snapshot:true}))" in SESSIONS_SRC
    assert "messages.findIndex(m=>m&&m._journal_snapshot&&m._live)" in helper_block
    assert "copy.assistant_msg_idx=startIdx+idx;" in helper_block
    assert "? _journalSnapshotToolCallsForMergedMessages(INFLIGHT[sid].toolCalls,S.messages)" in inflight_block
    assert "if(!INFLIGHT[sid].journalSnapshot){" in inflight_block
    assert "appendLiveToolCard(tc)" in inflight_block


def test_busy_journal_snapshot_renders_historical_tool_cards_inline():
    render_pos = UI_SRC.index("const renderJournalSnapshotTools=")
    block = UI_SRC[render_pos : render_pos + 3500]

    assert "S.busy&&Array.isArray(S.toolCalls)" in block
    assert ".some(tc=>tc&&tc._journal_snapshot)" in block
    assert "const shouldRenderToolCalls=!S.busy||renderJournalSnapshotTools;" in block
    assert "? (S.toolCalls||[]).filter(tc=>tc&&tc._journal_snapshot)" in block
    assert "for(const tc of renderableToolCalls)" in block
    assert "renderableToolCalls.length" in block


def test_error_reconnect_path_can_restore_from_journal():
    reconnect_pos = MESSAGES_SRC.index("setComposerStatus('Reconnecting")
    block = MESSAGES_SRC[reconnect_pos : reconnect_pos + 900]

    assert "st.active" in block
    assert "st.replay_available" in block
    assert "Restoring stream" in block
    assert "_runJournalReplayParams()" in block


def test_frontend_replay_cursor_uses_eventsource_last_event_id():
    cursor_pos = MESSAGES_SRC.index("function _rememberRunJournalCursor")
    block = MESSAGES_SRC[cursor_pos : cursor_pos + 1000]

    assert "e.lastEventId" in block
    assert "lastIndexOf(':')" in block
    assert "_lastRunJournalSeq=seq" in block
    assert "source.addEventListener(_runJournalEventName,_rememberRunJournalCursor)" in MESSAGES_SRC
    assert "const hasExplicitAfterSeq=Number.isFinite(explicitAfterSeq)&&explicitAfterSeq>=0;" in MESSAGES_SRC
    assert "fromStart?0:_runJournalReplayAfterSeq()" in MESSAGES_SRC
    assert "after_seq=${encodeURIComponent(String(afterSeq))}" in MESSAGES_SRC


def test_session_switch_replay_can_rebuild_from_start_or_resume_snapshot_cursor():
    params_pos = MESSAGES_SRC.index("function _runJournalReplayParams")
    block = MESSAGES_SRC[params_pos : params_pos + 1200]

    assert "options={}" in block
    assert "const fromStart=!!(options&&options.fromStart);" in block
    assert "const explicitAfterSeq=Number(options&&options.afterSeq);" in block
    assert "const afterSeq=hasExplicitAfterSeq?Math.max(0,explicitAfterSeq):(fromStart?0:_runJournalReplayAfterSeq());" in block
    assert "const afterEventId=hasExplicitAfterSeq?String(options.afterEventId||''):(fromStart?'':(_lastRunJournalEventId||''));" in block
    assert "? {afterSeq:replayAfterSeq,afterEventId:replayAfterEventId}" in MESSAGES_SRC
    assert "replayOnly?_runJournalReplayParams(replayOptions):''" in MESSAGES_SRC


def test_snapshot_reconnect_seeds_live_assistant_and_resumes_after_seq():
    attach_pos = MESSAGES_SRC.index("function attachLiveStream")
    block = MESSAGES_SRC[attach_pos : attach_pos + 2600]

    assert "const hasJournalSnapshotCursor=Number.isFinite(replayAfterSeq)&&replayAfterSeq>0;" in block
    assert "reconnecting&&(!replayFromJournal||hasJournalSnapshotCursor)" in block
    assert "let _lastRunJournalSeq=hasJournalSnapshotCursor?Math.max(0,replayAfterSeq):0;" in MESSAGES_SRC
    assert "let segmentStart=startFreshSegment?assistantText.length:0;" in block
    assert "const existingSegments=blocks.querySelectorAll('[data-live-assistant=\"1\"]');" in MESSAGES_SRC


def test_replayed_long_task_events_enter_the_same_live_timeline_handlers():
    """Run-journal replay must not grow a parallel long-task renderer.

    The run-state consistency contract depends on replayed journal events
    flowing through the same EventSource handlers as live streams.  Otherwise a
    live long task can render as Thinking -> progress text -> tool cards, while
    the same journaled event sequence replays as a flattened or reordered scene.
    """
    wire_pos = MESSAGES_SRC.index("function _wireSSE(source)")
    wire_block = MESSAGES_SRC[wire_pos : MESSAGES_SRC.index("async function _restoreSettledSession", wire_pos)]
    replay_events = [
        "reasoning",
        "interim_assistant",
        "tool",
        "tool_complete",
        "compressing",
        "compressed",
        "metering",
        "done",
        "apperror",
    ]

    for event_name in replay_events:
        assert f"source.addEventListener('{event_name}'" in wire_block, (
            f"{event_name} must be handled by the shared live/replay SSE pipeline"
        )

    assert "updateThinking(" in wire_block, "reasoning replay should use the live Thinking card path"
    assert "appendLiveToolCard(tc)" in wire_block, "tool replay should use live tool-card rendering"
    # Compression replay must dispatch through setCompressionUi(...). The handler
    # body may build the state object inline (`setCompressionUi({...})`) or hoist
    # it into a `state` variable first (`setCompressionUi(state)`) — both forms
    # use the same compression-card path, so accept either. Pinning the literal
    # `{` after the open-paren was over-specific and broke in v0.51.76 when
    # PR #2347 hoisted the state object to share it with `appendLiveCompressionCard`.
    assert ("setCompressionUi({" in wire_block) or ("setCompressionUi(state)" in wire_block), (
        "compression replay should use the compression card path"
    )
    assert "_runJournalReplayParams()" in MESSAGES_SRC, "replay attachments should enter _wireSSE via EventSource"


def test_run_journal_cursor_tracks_every_long_task_timeline_event():
    """Every user-visible long-task event needs cursor tracking for parity replay."""
    cursor_loop_pos = MESSAGES_SRC.index("for(const _runJournalEventName of [")
    cursor_loop = MESSAGES_SRC[cursor_loop_pos : MESSAGES_SRC.index("]", cursor_loop_pos)]
    timeline_events = [
        "token",
        "interim_assistant",
        "reasoning",
        "tool",
        "tool_complete",
        "compressing",
        "compressed",
        "metering",
        "done",
        "apperror",
        "cancel",
    ]

    for event_name in timeline_events:
        assert f"'{event_name}'" in cursor_loop, (
            f"{event_name} must advance the replay cursor to avoid duplicate timeline replay"
        )
