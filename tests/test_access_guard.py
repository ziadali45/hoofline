"""Static command-to-permission mapping."""

from __future__ import annotations

from hoofline.access_guard import permission_for


def test_mutating_commands_map_to_permissions() -> None:
    assert permission_for("owner", ("add",)) == "owner.create"
    assert permission_for("owner", ("archive",)) == "owner.archive"
    assert permission_for("invoice", ("issue",)) == "invoice.issue"
    assert permission_for("invoice", ("void",)) == "invoice.void"
    assert permission_for("invoice", ("generate",)) == "invoice.create"
    assert permission_for("lesson", ("book",)) == "lesson.manage"
    assert permission_for("user", ("add",)) == "user.manage"
    assert permission_for("dq", ("run",)) == "dq.run"
    assert permission_for("audit", ("export",)) == "audit.export"
    assert permission_for("facility", ("asset", "add")) == "facility.manage"
    assert permission_for("facility", ("work", "complete")) == "facility.manage"


def test_reads_need_no_permission() -> None:
    assert permission_for("owner", ("list",)) is None
    assert permission_for("invoice", ("show",)) is None
    assert permission_for("report", ("occupancy",)) is None
    assert permission_for("dq", ("list",)) is None
    assert permission_for("audit", ("verify",)) is None
    assert permission_for("perm", ("check",)) is None
    assert permission_for("version", ()) is None
    assert permission_for("facility", ("overdue",)) is None
    assert permission_for("facility", ("spend",)) is None
    assert permission_for("facility", ("health",)) is None
