from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.projects import ProjectInfo


@dataclass(frozen=True, slots=True)
class WorkflowCounts:
    documents: int = 0
    awaiting_ocr: int = 0
    ocr_failures: int = 0
    awaiting_extraction: int = 0
    pending_claims: int = 0
    pending_fields: int = 0
    pending_timeline: int = 0
    pending_nexus: int = 0
    pending_buddy: int = 0
    evidence_review: int = 0
    active_jobs: int = 0
    claims: int = 0
    unresolved_contradictions: int = 0
    stale_workspaces: int = 0


class WorkflowStatusService:
    def __init__(self, project: ProjectInfo):
        self.project = project

    def counts(self) -> WorkflowCounts:
        with sqlite3.connect(self.project.database_path) as connection:
            def count(query: str, args: tuple = ()) -> int:
                try:
                    return int(connection.execute(query, args).fetchone()[0])
                except sqlite3.Error:
                    return 0

            return WorkflowCounts(
                documents=count("SELECT COUNT(*) FROM documents"),
                awaiting_ocr=count(
                    "SELECT COUNT(*) FROM documents d LEFT JOIN ocr_results o "
                    "ON o.document_id=d.document_id WHERE o.document_id IS NULL"
                ),
                ocr_failures=count(
                    "SELECT COUNT(*) FROM ocr_pages WHERE state='unreadable_after_retry'"
                ),
                awaiting_extraction=count(
                    "SELECT COUNT(*) FROM document_processing "
                    "WHERE stage IN ('imported','queued','needs reanalysis','stale','failed')"
                ),
                pending_claims=count(
                    "SELECT COUNT(*) FROM intake_suggestions "
                    "WHERE suggestion_type='claim' AND status='pending'"
                ),
                pending_fields=count(
                    "SELECT COUNT(*) FROM claim_field_values WHERE value_state='pending'"
                ),
                pending_timeline=count(
                    "SELECT COUNT(*) FROM intake_suggestions "
                    "WHERE suggestion_type='timeline' AND status='pending'"
                ) + count("SELECT COUNT(*) FROM timeline_candidates WHERE status='pending'"),
                pending_nexus=count(
                    "SELECT COUNT(*) FROM imported_statements WHERE status='pending' "
                    "AND statement_type IN ('provider_nexus_letter','claimant_nexus_statement')"
                ),
                pending_buddy=count(
                    "SELECT COUNT(*) FROM imported_statements WHERE status='pending' "
                    "AND statement_type='buddy_witness_statement'"
                ),
                evidence_review=count(
                    "SELECT COUNT(*) FROM evidence WHERE review_status='unreviewed'"
                ),
                active_jobs=count(
                    "SELECT COUNT(*) FROM jobs "
                    "WHERE status IN ('queued','running','cancelling')"
                ),
                claims=count("SELECT COUNT(*) FROM claims"),
                unresolved_contradictions=count(
                    "SELECT COUNT(*) FROM intake_suggestions "
                    "WHERE suggestion_type='contradiction' AND status='pending'"
                ),
                stale_workspaces=count(
                    "SELECT COUNT(*) FROM workspace_staleness WHERE stale=1"
                ),
            )

    def last_task(self) -> str:
        with sqlite3.connect(self.project.database_path) as connection:
            try:
                row = connection.execute(
                    "SELECT job_type,status,message FROM jobs "
                    "WHERE status IN ('completed','failed','cancelled') "
                    "ORDER BY updated_at DESC LIMIT 1"
                ).fetchone()
            except sqlite3.Error:
                row = None
        return (
            f"{row[0].replace('_', ' ').title()}: {row[1].title()} — {row[2]}"
            if row else "No completed task recorded"
        )


class DashboardPage(QWidget):
    action_requested = Signal(str)

    def __init__(self, project: ProjectInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self.status_service = WorkflowStatusService(project)
        title = QLabel("Project Dashboard")
        title.setStyleSheet("font-size: 24px; font-weight: 650;")
        self.project_name = QLabel(project.name)
        self.project_name.setStyleSheet("font-size: 16px;")
        self.cards = QGridLayout()
        self.card_labels: dict[str, QLabel] = {}
        definitions = (
            ("documents", "Documents"),
            ("claims", "Claims"),
            ("pending_fields", "Pending extracted fields"),
            ("pending_timeline", "Pending timeline events"),
            ("evidence_review", "Evidence awaiting review"),
            ("pending_nexus", "Pending nexus imports"),
            ("pending_buddy", "Pending buddy imports"),
            ("ocr_failures", "Failed OCR pages"),
            ("unresolved_contradictions", "Unresolved contradictions"),
            ("stale_workspaces", "Stale downstream analyses"),
        )
        for index, (key, label) in enumerate(definitions):
            frame = QFrame()
            frame.setFrameShape(QFrame.Shape.StyledPanel)
            count = QLabel("0")
            count.setStyleSheet("font-size: 24px; font-weight: 700;")
            text = QLabel(label)
            text.setWordWrap(True)
            box = QVBoxLayout(frame)
            box.addWidget(count)
            box.addWidget(text)
            self.cards.addWidget(frame, index // 5, index % 5)
            self.card_labels[key] = count
        self.last_task = QLabel()
        self.last_task.setWordWrap(True)
        primary = QHBoxLayout()
        for label, action in (
            ("Import Documents", "import"),
            ("Process New Documents", "process"),
            ("Review Extracted Data", "review"),
            ("Open Claims", "claims"),
            ("Generate Submission", "submission"),
        ):
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, name=action: self.action_requested.emit(name))
            primary.addWidget(button)
        primary.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(self.project_name)
        layout.addLayout(primary)
        layout.addLayout(self.cards)
        layout.addWidget(self.last_task)
        layout.addStretch()
        self.refresh()

    def refresh(self) -> None:
        counts = self.status_service.counts()
        for key, label in self.card_labels.items():
            label.setText(str(getattr(counts, key)))
        self.last_task.setText(f"Last completed task: {self.status_service.last_task()}")


class WorkflowStatusPanel(QWidget):
    workspace_requested = Signal(str)

    ITEMS = (
        ("Documents", "documents", "documents"),
        ("Awaiting OCR", "awaiting_ocr", "ocr"),
        ("OCR failures", "ocr_failures", "ocr"),
        ("Awaiting extraction", "awaiting_extraction", "intake"),
        ("Pending claim suggestions", "pending_claims", "claims"),
        ("Pending field updates", "pending_fields", "claims"),
        ("Pending timeline events", "pending_timeline", "timeline"),
        ("Pending nexus imports", "pending_nexus", "nexus"),
        ("Pending buddy statements", "pending_buddy", "statements"),
        ("Evidence awaiting review", "evidence_review", "evidence"),
        ("Active jobs", "active_jobs", "intake"),
    )

    def __init__(self, project: ProjectInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.status_service = WorkflowStatusService(project)
        title = QLabel("Workflow Status")
        title.setStyleSheet("font-weight: 650;")
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Task", "Count"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAccessibleName("Project workflow status and pending task counts")
        self.tree.itemActivated.connect(self._open)
        self.tree.itemClicked.connect(self._open)
        self.last_task = QLabel()
        self.last_task.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(title)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.last_task)
        self.refresh()

    def refresh(self) -> None:
        counts = self.status_service.counts()
        self.tree.clear()
        for label, key, workspace in self.ITEMS:
            item = QTreeWidgetItem([label, str(getattr(counts, key))])
            item.setData(0, Qt.ItemDataRole.UserRole, workspace)
            item.setToolTip(0, f"Open {workspace.replace('_', ' ')}")
            self.tree.addTopLevelItem(item)
        self.tree.resizeColumnToContents(0)
        self.last_task.setText(f"Last task: {self.status_service.last_task()}")

    def _open(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        workspace = item.data(0, Qt.ItemDataRole.UserRole)
        if workspace:
            self.workspace_requested.emit(str(workspace))
