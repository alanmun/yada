"""The draggable live transcript must leave keyboard focus in the paste target."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from yada.ui.overlay import MAX_CHARS, LiveOverlay, _tail


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def overlay(qapp):
    panel = LiveOverlay()
    yield panel
    panel.dismiss()


def test_it_never_takes_focus(overlay):
    """Activating itself would steal focus from the window being dictated into."""
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert overlay.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert overlay.windowFlags() & Qt.WindowType.Tool


def test_drag_from_text_sticks_across_updates_and_dictations(overlay, qapp):
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    assert overlay.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert not overlay.windowFlags() & Qt.WindowType.WindowTransparentForInput
    overlay.begin()
    overlay.set_pending(1)
    overlay.set_partial("drag me")
    qapp.processEvents()
    for label in (overlay.status, overlay.text, overlay.pending):
        assert overlay.childAt(label.geometry().center()) is None
    start = overlay.text.geometry().center()
    delta = QPoint(-80, -120)
    expected = overlay.pos() + delta
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(overlay, start + delta)
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=start)
    assert overlay.pos() == expected
    overlay.set_partial("more words " * 25)
    assert overlay.pos() == expected
    overlay.dismiss()
    overlay.begin()
    assert overlay.pos() == expected


def test_it_stays_above_the_window_being_dictated_into(overlay):
    assert overlay.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert overlay.windowFlags() & Qt.WindowType.FramelessWindowHint


def test_listening_becomes_live_when_a_delta_arrives(overlay, qapp):
    overlay.begin()
    qapp.processEvents()
    assert overlay.status.text() == "Listening…"
    assert overlay.text.text() == ""

    overlay.set_partial("the quick brown fox")
    qapp.processEvents()
    assert "live" in overlay.status.text().lower()
    assert overlay.text.text() == "the quick brown fox"


def test_a_dictation_that_never_streams_never_claims_to(overlay, qapp):
    """No deltas means the status stays "Listening", which is the honest answer."""
    overlay.begin()
    overlay.set_status("Finishing…")
    qapp.processEvents()
    assert "live" not in overlay.status.text().lower()


def test_the_finished_status_is_whatever_the_caller_says(overlay, qapp):
    overlay.finish("some words", status="Done — uploaded on stop")
    qapp.processEvents()
    assert overlay.status.text() == "Done — uploaded on stop"
    assert overlay.text.text() == "some words"


def test_a_problem_is_shown_even_with_no_dictation_running(overlay, qapp):
    overlay.report("Live transcription unavailable, using the recording instead")
    qapp.processEvents()
    assert overlay.isVisible()
    assert "unavailable" in overlay.text.text()


def test_disabling_it_hides_it_and_keeps_it_hidden(overlay, qapp):
    overlay.begin()
    qapp.processEvents()
    assert overlay.isVisible()

    overlay.set_enabled(False)
    qapp.processEvents()
    assert not overlay.isVisible()

    overlay.begin()
    overlay.set_partial("still nothing")
    qapp.processEvents()
    assert not overlay.isVisible(), "an overlay turned off must stay off"


def test_long_text_keeps_the_most_recent_words():
    """A live transcript is written at the end, so that is the end to keep."""
    tail = _tail("start " + "x" * 500 + " finish")
    assert tail.endswith("finish")
    assert tail.startswith("…")
    assert len(tail) <= MAX_CHARS + 1


def test_whitespace_is_collapsed():
    assert _tail("  two   words \n here ") == "two words here"


def test_empty_text_is_harmless():
    assert _tail("") == ""
    assert _tail(None) == ""


def test_pending_work_is_separate_from_live_text(overlay, qapp):
    overlay.begin()
    overlay.set_pending(2)
    overlay.set_partial("more to say")
    qapp.processEvents()
    assert overlay.pending.isVisible()
    assert overlay.pending.text() == "Finishing 2 previous dictations…"
    assert overlay.text.text() == "more to say"
    overlay.set_pending(1)
    assert overlay.pending.text() == "Finishing previous dictation…"
    overlay.set_pending(0)
    assert not overlay.pending.isVisible()
    assert overlay.text.text() == "more to say"


def test_window_title_is_what_the_kwin_placement_script_matches(overlay):
    """On KDE Wayland this title is the only way KWin can find the overlay to place it."""
    from yada.ui.kwin_placement import OVERLAY_TITLE

    assert overlay.windowTitle() == OVERLAY_TITLE


def test_live_panel_brightens_only_under_pointer(overlay, monkeypatch):
    from PySide6.QtCore import QPoint

    monkeypatch.setattr("yada.ui.overlay.QGuiApplication.platformName", lambda: "xcb")
    pointer = QPoint(-100, -100)
    monkeypatch.setattr("yada.ui.overlay.QCursor.pos", lambda: pointer)
    overlay.begin()
    assert overlay.windowOpacity() == pytest.approx(0.1, abs=0.005)
    pointer = overlay.frameGeometry().center()
    overlay._update_opacity()
    assert overlay.windowOpacity() == pytest.approx(0.8, abs=0.005)
    pointer = QPoint(-100, -100)
    overlay._update_opacity()
    assert overlay.windowOpacity() == pytest.approx(0.1, abs=0.005)
    overlay.report("Connection lost")
    assert overlay.windowOpacity() == pytest.approx(0.8, abs=0.005)
    assert not overlay._hover_timer.isActive()
    overlay.begin()
    assert overlay._hover_timer.isActive()
    overlay.dismiss()
    assert not overlay._hover_timer.isActive()
