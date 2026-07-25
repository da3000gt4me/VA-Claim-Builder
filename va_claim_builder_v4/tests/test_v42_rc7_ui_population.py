from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from core.claims import ClaimManager
from core.documents import DocumentManager
from core.intake import AutomatedIntakeOrchestrator, ClaimFieldValueManager, IntakeManager
from core.projects import AppPaths, ProjectManager
from core.rating_strategy import RatingStrategyManager
from core.release_smoke import run_packaged_population_workflow
from core.version import BUILD_VERSION, DISPLAY_VERSION
from ui_qt.claims_page import ClaimsPage
from ui_qt.main_window import MainWindow


def project(tmp_path: Path):
    paths = AppPaths(root=tmp_path / "app").ensure()
    return ProjectManager(paths).create_project("RC7 UI"), paths


def app():
    return QApplication.instance() or QApplication([])


def add_medical_record(item, tmp_path: Path):
    source = tmp_path / "medical-record.txt"
    source.write_text(
        "MEDICAL RECORD\nEncounter 03/14/2025\nProvider: Dr. Alex Smith\n"
        "Facility: North Clinic\nSpecialty: Neurology\n"
        "Assessment: Cervical radiculopathy M54.12\n"
        "Medication: Gabapentin\nMRI impression: foraminal narrowing\n"
        "Functional impact: limited lifting and work",
        encoding="utf-8",
    )
    document, _ = DocumentManager(item).import_file(source)
    return document


def test_rc7_version_and_schema_migration(tmp_path):
    item, paths = project(tmp_path)
    ProjectManager(paths).open_project(item.root)
    ProjectManager(paths).open_project(item.root)
    with sqlite3.connect(item.database_path) as connection:
        version = connection.execute(
            "SELECT value FROM schema_metadata WHERE key='schema_version'"
        ).fetchone()
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    assert BUILD_VERSION.startswith("4.2.0rc7")
    assert DISPLAY_VERSION == "4.2.0 RC7"
    assert version == ("12",)
    assert {"claim_field_values", "workspace_staleness"} <= tables


def test_main_window_is_resizable_and_horizontal_workspace_tabs_are_removed(tmp_path):
    application = app()
    item, _ = project(tmp_path)
    window = MainWindow(item)
    window.show()
    application.processEvents()
    assert window.minimumWidth() <= 880
    assert window.maximumWidth() > 10000
    assert not hasattr(window, "tabs")
    window.resize(920, 640)
    application.processEvents()
    assert (window.width(), window.height()) == (920, 640)
    window.showMaximized()
    application.processEvents()
    assert window.isMaximized()
    window.showNormal()
    application.processEvents()
    assert not window.isMaximized()
    window.close()


def test_left_navigation_groups_workspaces_collapse_and_workflow_actions(tmp_path):
    application = app()
    item, _ = project(tmp_path)
    window = MainWindow(item)
    groups = [
        window.navigation.topLevelItem(index).text(0)
        for index in range(window.navigation.topLevelItemCount())
    ]
    assert groups == ["PROJECT", "CLAIM DEVELOPMENT", "ANALYSIS", "OUTPUT", "SYSTEM"]
    assert {
        "dashboard", "documents", "ocr", "intake", "claims", "evidence",
        "timeline", "nexus", "statements", "dbq", "rating", "optimizer",
        "submission", "settings",
    } == set(window.workspace_names)
    window.navigate("timeline")
    assert window.current_workspace == "timeline"
    window.set_navigation_collapsed(True)
    assert window.navigation_dock.maximumWidth() == 72
    window.set_navigation_collapsed(False)
    assert window.navigation_dock.maximumWidth() == 420
    action_text = {action.text() for action in window.workflow_actions.values()}
    assert {
        "Import Documents", "Process New Documents", "Reprocess OCR",
        "Extract and Populate Data", "Load Pending Data Into Current Form",
        "Review Extracted Data", "Rebuild Medical Timeline",
        "Refresh Current Workspace", "Validate Project", "Generate Submission",
        "Cancel Active Task",
    } <= action_text
    window.close()
    application.processEvents()


def test_geometry_workspace_and_navigation_state_persist_and_offscreen_recovers(tmp_path):
    application = app()
    item, _ = project(tmp_path)
    first = MainWindow(item)
    first.resize(940, 650)
    first.navigate("claims")
    first.set_navigation_collapsed(True)
    first._save_layout()
    first.close()
    second = MainWindow(item)
    assert second.current_workspace == "claims"
    assert second.navigation_collapsed
    assert second.width() >= second.minimumWidth()
    second.move(100000, 100000)
    second._save_layout()
    second.close()
    recovered = MainWindow(item)
    assert recovered._geometry_on_screen()
    recovered.reset_window_layout()
    assert recovered.current_workspace == "dashboard"
    assert not recovered.navigation_collapsed
    recovered.close()
    application.processEvents()


def test_pending_values_are_visible_loadable_and_confirmed_values_are_protected(tmp_path):
    application = app()
    item, _ = project(tmp_path)
    claim = ClaimManager(item).create(
        "Cervical radiculopathy",
        description="User-confirmed narrative",
    )
    document = add_medical_record(item, tmp_path)
    summary = AutomatedIntakeOrchestrator(item).analyze_document(document.document_id)
    assert summary.documents_processed == 1
    fields = ClaimFieldValueManager(item)
    assert fields.pending(claim.claim_id)
    page = ClaimsPage(item)
    page._load_claim(claim.claim_id)
    assert "Extracted data available" in page.pending_summary.text()
    assert "Pending suggestion" in page.field_status["current_diagnosis"].text()
    result = page.load_pending_values(show_dialog=False)
    assert result["accepted"] > 0
    assert "Cervical radiculopathy" in page.current_diagnosis.toPlainText()
    assert ClaimManager(item).get(claim.claim_id).description == "User-confirmed narrative"
    stale = {row["workspace"] for row in fields.stale_workspaces(claim.claim_id)}
    assert stale == {"rating_strategy", "claim_optimizer", "submission_builder"}
    page.deleteLater()
    application.processEvents()


def test_reject_and_reopen_preserve_field_decisions(tmp_path):
    item, paths = project(tmp_path)
    claim = ClaimManager(item).create("Cervical radiculopathy")
    fields = ClaimFieldValueManager(item)
    rejected = fields.add_pending(
        claim.claim_id, "symptoms", "Synthetic tingling",
        confidence=.8,
    )
    accepted = fields.add_pending(
        claim.claim_id, "current_diagnosis", "Cervical radiculopathy M54.12",
        confidence=.9,
    )
    assert rejected and accepted
    fields.decide(rejected.value_id, "rejected")
    fields.decide(accepted.value_id, "accepted")
    reopened = ProjectManager(paths).open_project(item.root)
    reopened_fields = ClaimFieldValueManager(reopened)
    assert reopened_fields.get(rejected.value_id).value_state == "rejected"
    assert reopened_fields.get(accepted.value_id).value_state == "accepted"
    assert ClaimManager(reopened).get(claim.claim_id).current_diagnosis.endswith("M54.12")


def test_pending_claim_suggestion_loads_into_real_claim_form(tmp_path):
    application = app()
    item, _ = project(tmp_path)
    source = tmp_path / "form-20-0995.txt"
    source.write_text(
        "VA FORM 20-0995 SUPPLEMENTAL CLAIM\nSECTION 21A\n"
        "CONDITION: Migraine headaches\nSECONDARY TO: Cervical radiculopathy\n"
        "DESCRIPTION: Headaches follow neck flares\n"
        "SERVICE EVENT: Training vehicle accident",
        encoding="utf-8",
    )
    document, _ = DocumentManager(item).import_file(source)
    AutomatedIntakeOrchestrator(item).analyze_document(document.document_id)
    page = ClaimsPage(item)
    suggestion_row = next(
        row for row in range(page.table.rowCount())
        if page.table.item(row, 0).data(Qt.ItemDataRole.UserRole + 1) == "suggestion"
    )
    page.table.selectRow(suggestion_row)
    page._load_selected()
    assert page.condition.text() == "Migraine headaches"
    assert page.secondary_to.text() == "Cervical radiculopathy"
    result = page.load_pending_values(show_dialog=False)
    assert result["accepted"] == 1
    created = ClaimManager(item).get(page.current_id)
    assert created.condition_name == "Migraine headaches"
    assert created.secondary_to == "Cervical radiculopathy"
    assert created.service_event == "Training vehicle accident"
    page.deleteLater()
    application.processEvents()


def test_rating_history_is_preserved_when_claim_fields_mark_analysis_stale(tmp_path):
    item, _ = project(tmp_path)
    claim = ClaimManager(item).create("Migraine headaches")
    strategy = RatingStrategyManager(item).create(
        claim.claim_id, status="completed", generated_reasoning="Historical result"
    )
    fields = ClaimFieldValueManager(item)
    value = fields.add_pending(claim.claim_id, "symptoms", "Prostrating headaches", confidence=.9)
    assert value
    fields.decide(value.value_id, "accepted")
    assert RatingStrategyManager(item).get(strategy.strategy_id).generated_reasoning == "Historical result"
    assert any(
        row["workspace"] == "rating_strategy"
        for row in fields.stale_workspaces(claim.claim_id)
    )


def test_source_mode_population_smoke_uses_real_forms_and_local_data(tmp_path):
    application = app()
    manager = ProjectManager(AppPaths(root=tmp_path / "smoke").ensure())
    output = tmp_path / "packaged-population-result.json"
    result = run_packaged_population_workflow(manager, output)
    assert output.is_file()
    assert all(result.values()), json.dumps(result, indent=2)
    application.processEvents()
