from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.claims import CLAIM_STATUSES, CLAIM_TYPES, ClaimManager
from core.intake import (
    FIELD_LABELS,
    ClaimFieldValueManager,
    FieldValue,
    IntakeManager,
)
from core.projects import ProjectInfo


class PendingFieldDialog(QDialog):
    """Selective, provenance-visible preview before pending values are accepted."""

    def __init__(self, values: list[FieldValue], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Load Pending Data Into Current Form")
        self.resize(850, 460)
        guidance = QLabel(
            "Choose extracted values to load. Confirmed user values are protected; "
            "conflicts remain pending for explicit review."
        )
        guidance.setWordWrap(True)
        self.table = QTableWidget(len(values), 6)
        self.table.setHorizontalHeaderLabels(
            ["Load", "Field", "Proposed value", "Confidence", "Source", "Conflict"]
        )
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        for row, value in enumerate(values):
            check = QTableWidgetItem()
            check.setFlags(check.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(
                Qt.CheckState.Checked
                if value.confidence >= .70 and value.conflict_status == "none"
                else Qt.CheckState.Unchecked
            )
            check.setData(Qt.ItemDataRole.UserRole, value.value_id)
            self.table.setItem(row, 0, check)
            source = value.source_document_id or "Local project source"
            cells = (
                FIELD_LABELS.get(value.field_name, value.field_name.replace("_", " ").title()),
                value.value_text,
                f"{value.confidence:.0%}",
                source,
                value.conflict_status.replace("_", " ").title(),
            )
            for column, text in enumerate(cells, start=1):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.table.setItem(row, column, item)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Load Selected Values")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(guidance)
        layout.addWidget(self.table, 1)
        layout.addWidget(buttons)

    def selected_ids(self) -> list[str]:
        return [
            str(self.table.item(row, 0).data(Qt.ItemDataRole.UserRole))
            for row in range(self.table.rowCount())
            if self.table.item(row, 0).checkState() == Qt.CheckState.Checked
        ]


class ClaimsPage(QWidget):
    data_changed = Signal()

    STANDARD_FIELDS = (
        "condition_name",
        "claim_type",
        "secondary_to",
        "description",
        "service_event",
        "current_diagnosis",
        "symptoms",
        "notes",
    )

    def __init__(self, project: ProjectInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self.manager = ClaimManager(project)
        self.intake = IntakeManager(project)
        self.field_values = ClaimFieldValueManager(project)
        self.current_id: str | None = None
        self.current_suggestion_id: str | None = None

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Condition", "Type", "Status", "Secondary to", "Pending"]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._load_selected)
        self.table.horizontalHeader().setStretchLastSection(True)

        self.condition = QLineEdit()
        self.claim_type = QComboBox()
        self.claim_type.addItems(CLAIM_TYPES)
        self.status = QComboBox()
        self.status.addItems(CLAIM_STATUSES)
        self.secondary_to = QLineEdit()
        self.description = QTextEdit()
        self.service_event = QTextEdit()
        self.current_diagnosis = QTextEdit()
        self.symptoms = QTextEdit()
        self.notes = QTextEdit()
        self.widgets = {
            "condition_name": self.condition,
            "claim_type": self.claim_type,
            "secondary_to": self.secondary_to,
            "description": self.description,
            "service_event": self.service_event,
            "current_diagnosis": self.current_diagnosis,
            "symptoms": self.symptoms,
            "notes": self.notes,
        }
        self.field_status: dict[str, QLabel] = {}
        form = QFormLayout()
        for field_name, label in (
            ("condition_name", "Condition"),
            ("claim_type", "Claim type"),
            ("status", "Status"),
            ("secondary_to", "Secondary to"),
            ("description", "Description"),
            ("service_event", "In-service event / exposure"),
            ("current_diagnosis", "Current diagnosis"),
            ("symptoms", "Symptoms / functional impact"),
            ("notes", "Notes"),
        ):
            widget = self.status if field_name == "status" else self.widgets[field_name]
            if field_name == "status":
                form.addRow(label, widget)
                continue
            container = QWidget()
            container_layout = QVBoxLayout(container)
            container_layout.setContentsMargins(0, 0, 0, 0)
            container_layout.setSpacing(2)
            indicator = QLabel("User entry")
            indicator.setAccessibleName(f"{label} value status")
            indicator.setStyleSheet("font-size: 11px; color: #5f6368;")
            indicator.setWordWrap(True)
            container_layout.addWidget(widget)
            container_layout.addWidget(indicator)
            self.field_status[field_name] = indicator
            form.addRow(label, container)
        editor = QWidget()
        editor.setLayout(form)
        editor_scroll = QScrollArea()
        editor_scroll.setWidgetResizable(True)
        editor_scroll.setWidget(editor)

        self.pending_summary = QLabel("Extracted data available: 0 fields")
        self.pending_summary.setAccessibleName("Pending extracted claim data count")
        self.pending_summary.setStyleSheet("font-weight: 600;")
        self.review_pending_button = QPushButton("Review")
        self.review_pending_button.clicked.connect(lambda: self.detail_tabs.setCurrentIndex(1))
        self.load_pending_button = QPushButton("Load Pending Data Into Current Form")
        self.load_pending_button.clicked.connect(self.load_pending_values)
        self.load_high_button = QPushButton("Load All Non-Conflicting")
        self.load_high_button.clicked.connect(lambda: self.load_pending_values(show_dialog=False))
        self.reject_pending_button = QPushButton("Reject Selected Suggestions")
        self.reject_pending_button.clicked.connect(self.reject_selected_pending)
        self.view_sources_button = QPushButton("View Sources")
        self.view_sources_button.clicked.connect(lambda: self.detail_tabs.setCurrentIndex(1))
        contextual = QHBoxLayout()
        contextual.addWidget(self.pending_summary)
        for button in (
            self.review_pending_button,
            self.load_pending_button,
            self.load_high_button,
            self.reject_pending_button,
            self.view_sources_button,
        ):
            contextual.addWidget(button)
        contextual.addStretch()

        self.pending_table = QTableWidget(0, 6)
        self.pending_table.setHorizontalHeaderLabels(
            ["State", "Field", "Value", "Confidence", "Source", "Conflict"]
        )
        self.pending_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.pending_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.pending_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.pending_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        pending_tab = QWidget()
        pending_layout = QVBoxLayout(pending_tab)
        pending_layout.addWidget(
            QLabel(
                "Pending values are displayed here and beside their form fields. "
                "Accepted values are retained with provenance; rejected values remain rejected."
            )
        )
        pending_layout.addWidget(self.pending_table, 1)

        self.detail_tabs = QTabWidget()
        self.detail_tabs.addTab(editor_scroll, "Claim Form")
        self.detail_tabs.addTab(pending_tab, "Extracted Data & Sources")

        splitter = QSplitter()
        splitter.setObjectName("claims_splitter")
        splitter.addWidget(self.table)
        splitter.addWidget(self.detail_tabs)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setChildrenCollapsible(True)
        self.splitter = splitter

        new_button = QPushButton("New Claim")
        new_button.clicked.connect(self.clear_editor)
        save_button = QPushButton("Save Claim")
        save_button.clicked.connect(self.save)
        delete_button = QPushButton("Delete")
        delete_button.clicked.connect(self.delete)
        up_button = QPushButton("Move Up")
        up_button.clicked.connect(lambda: self.move(-1))
        down_button = QPushButton("Move Down")
        down_button.clicked.connect(lambda: self.move(1))
        buttons = QHBoxLayout()
        for button in (new_button, save_button, delete_button, up_button, down_button):
            buttons.addWidget(button)
        buttons.addStretch()

        heading = QLabel("Claims Workspace")
        heading.setStyleSheet("font-size: 22px; font-weight: 600;")
        layout = QVBoxLayout(self)
        layout.addWidget(heading)
        layout.addLayout(buttons)
        layout.addLayout(contextual)
        layout.addWidget(splitter, 1)
        self.refresh()

    def refresh(self) -> None:
        selected_id = self.current_id
        claims = self.manager.list_claims()
        unlinked = [
            item for item in self.intake.list_suggestions(status="pending", suggestion_type="claim")
            if not item.claim_id
        ]
        self.table.blockSignals(True)
        self.table.setRowCount(len(claims) + len(unlinked))
        for row, claim in enumerate(claims):
            pending = len(self.field_values.pending(claim.claim_id))
            values = (
                claim.condition_name,
                claim.claim_type,
                claim.status,
                claim.secondary_to,
                str(pending),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, claim.claim_id)
                item.setData(Qt.ItemDataRole.UserRole + 1, "claim")
                self.table.setItem(row, column, item)
        for offset, suggestion in enumerate(unlinked, start=len(claims)):
            payload = suggestion.payload
            values = (
                str(payload.get("proposed_condition_name") or suggestion.title),
                str(payload.get("possible_claim_type") or "direct"),
                "Pending extracted claim",
                str(payload.get("secondary_to") or ""),
                "Review",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, suggestion.suggestion_id)
                item.setData(Qt.ItemDataRole.UserRole + 1, "suggestion")
                item.setToolTip("Pending extracted claim suggestion; not user-confirmed.")
                self.table.setItem(offset, column, item)
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        if selected_id:
            for row in range(self.table.rowCount()):
                if self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) == selected_id:
                    self.table.selectRow(row)
                    break
        if self.current_id:
            self._refresh_pending()
        self._update_actions()

    def clear_editor(self) -> None:
        self.current_id = None
        self.current_suggestion_id = None
        self.condition.clear()
        self.claim_type.setCurrentText("direct")
        self.status.setCurrentText("draft")
        self.secondary_to.clear()
        for field in (
            self.description,
            self.service_event,
            self.current_diagnosis,
            self.symptoms,
            self.notes,
        ):
            field.clear()
        for field_name in self.field_status:
            self._set_indicator(field_name, "Missing", "missing")
        self.pending_table.setRowCount(0)
        self.pending_summary.setText("Extracted data available: 0 fields")
        self.table.clearSelection()
        self._update_actions()

    def _load_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0 or self.table.item(row, 0) is None:
            return
        record_id = str(self.table.item(row, 0).data(Qt.ItemDataRole.UserRole))
        record_type = str(self.table.item(row, 0).data(Qt.ItemDataRole.UserRole + 1))
        if record_type == "suggestion":
            self._load_claim_suggestion(record_id)
            return
        claim = self.manager.get(record_id)
        self.current_id = claim.claim_id
        self.current_suggestion_id = None
        self.condition.setText(claim.condition_name)
        self.claim_type.setCurrentText(claim.claim_type)
        self.status.setCurrentText(claim.status)
        self.secondary_to.setText(claim.secondary_to)
        self.description.setPlainText(claim.description)
        self.service_event.setPlainText(claim.service_event)
        self.current_diagnosis.setPlainText(claim.current_diagnosis)
        self.symptoms.setPlainText(claim.symptoms)
        self.notes.setPlainText(claim.notes)
        self._refresh_pending()
        self._update_actions()

    def _load_claim_suggestion(self, suggestion_id: str) -> None:
        suggestion = self.intake.get_suggestion(suggestion_id)
        payload = suggestion.payload
        self.current_id = None
        self.current_suggestion_id = suggestion_id
        self.condition.setText(str(payload.get("proposed_condition_name") or suggestion.title))
        self.claim_type.setCurrentText(str(payload.get("possible_claim_type") or "direct"))
        self.status.setCurrentText("draft")
        self.secondary_to.setText(str(payload.get("secondary_to") or ""))
        self.description.setPlainText(str(payload.get("description") or ""))
        self.service_event.setPlainText(str(payload.get("service_event") or ""))
        self.current_diagnosis.clear()
        self.symptoms.clear()
        self.notes.clear()
        for field_name in self.field_status:
            value = self._widget_text(field_name)
            self._set_indicator(
                field_name,
                f"Pending extracted suggestion · {suggestion.confidence:.0%}",
                "pending" if value else "missing",
            )
        self.pending_table.setRowCount(1)
        values = (
            "Pending",
            "New claim",
            self.condition.text(),
            f"{suggestion.confidence:.0%}",
            suggestion.document_id,
            "None",
        )
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setData(Qt.ItemDataRole.UserRole, suggestion_id)
            self.pending_table.setItem(0, column, item)
        self.pending_summary.setText("Extracted data available: new claim with populated fields")
        self._update_actions()

    def _refresh_pending(self) -> None:
        if not self.current_id:
            return
        rows = self.field_values.list(claim_id=self.current_id)
        self.pending_table.setRowCount(len(rows))
        for row, value in enumerate(rows):
            cells = (
                value.value_state.title(),
                FIELD_LABELS.get(value.field_name, value.field_name.replace("_", " ").title()),
                value.value_text,
                f"{value.confidence:.0%}",
                value.source_document_id or "User / local project",
                value.conflict_status.replace("_", " ").title(),
            )
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, value.value_id)
                item.setToolTip(text)
                self.pending_table.setItem(row, column, item)
        pending = [row for row in rows if row.value_state == "pending"]
        self.pending_summary.setText(f"Extracted data available: {len(pending)} field(s)")
        for field_name in self.field_status:
            confirmed = next(
                (row for row in rows if row.field_name == field_name and row.value_state == "confirmed"),
                None,
            )
            accepted = next(
                (row for row in rows if row.field_name == field_name and row.value_state == "accepted"),
                None,
            )
            suggested = next(
                (row for row in rows if row.field_name == field_name and row.value_state == "pending"),
                None,
            )
            current_text = self._widget_text(field_name)
            if confirmed:
                self._set_indicator(field_name, "Confirmed user value", "confirmed")
            elif accepted:
                self._set_indicator(
                    field_name,
                    f"Accepted extracted data · {accepted.confidence:.0%} · source available",
                    "accepted",
                )
            elif suggested:
                self._set_indicator(
                    field_name,
                    f"Pending suggestion: {suggested.value_text[:160]} · {suggested.confidence:.0%}",
                    "conflict" if suggested.conflict_status != "none" else "pending",
                )
                if not current_text:
                    self._set_placeholder(field_name, f"Suggested: {suggested.value_text}")
            elif current_text:
                self._set_indicator(field_name, "Existing claim value", "confirmed")
            else:
                self._set_indicator(field_name, "Missing", "missing")
        self._update_actions()

    def load_pending_values(
        self,
        *,
        show_dialog: bool = True,
        value_ids: list[str] | None = None,
    ) -> dict[str, int]:
        if self.current_suggestion_id and not self.current_id:
            suggestion = self.intake.decide(self.current_suggestion_id, "accepted")
            self.current_id = suggestion.claim_id
            self.current_suggestion_id = None
            self.refresh()
            self._select_claim(self.current_id)
            result = {"accepted": 1, "conflicts": 0, "skipped": 0}
            self.data_changed.emit()
            return result
        if not self.current_id:
            return {"accepted": 0, "conflicts": 0, "skipped": 0}
        pending = self.field_values.pending(self.current_id)
        if not pending:
            if show_dialog:
                QMessageBox.information(self, "Pending Data", "No pending values are available.")
            return {"accepted": 0, "conflicts": 0, "skipped": 0}
        selected = value_ids
        if show_dialog and value_ids is None:
            dialog = PendingFieldDialog(pending, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return {"accepted": 0, "conflicts": 0, "skipped": 0}
            selected = dialog.selected_ids()
        if selected is None:
            selected = [
                value.value_id for value in pending
                if value.confidence >= .70 and value.conflict_status == "none"
            ]
        result = self.field_values.accept_non_conflicting(self.current_id, selected)
        self._load_claim(self.current_id)
        self.refresh()
        self.data_changed.emit()
        if show_dialog:
            QMessageBox.information(
                self,
                "Pending Data Loaded",
                f"Loaded {result['accepted']} field(s). "
                f"{result['conflicts']} conflict(s) remained pending; "
                f"{result['skipped']} alternate value(s) were left for review.",
            )
        return result

    def reject_selected_pending(self) -> int:
        ids = {
            str(self.pending_table.item(index.row(), 0).data(Qt.ItemDataRole.UserRole))
            for index in self.pending_table.selectionModel().selectedRows()
            if self.pending_table.item(index.row(), 0)
        }
        if self.current_suggestion_id and not self.current_id:
            self.intake.decide(self.current_suggestion_id, "rejected")
            self.clear_editor()
            self.refresh()
            self.data_changed.emit()
            return 1
        count = 0
        for value_id in ids:
            try:
                value = self.field_values.get(value_id)
            except KeyError:
                continue
            if value.value_state == "pending":
                self.field_values.decide(value_id, "rejected")
                count += 1
        self._refresh_pending()
        self.data_changed.emit()
        return count

    def _values(self) -> dict[str, str]:
        return {
            "condition_name": self.condition.text(),
            "claim_type": self.claim_type.currentText(),
            "status": self.status.currentText(),
            "secondary_to": self.secondary_to.text(),
            "description": self.description.toPlainText(),
            "service_event": self.service_event.toPlainText(),
            "current_diagnosis": self.current_diagnosis.toPlainText(),
            "symptoms": self.symptoms.toPlainText(),
            "notes": self.notes.toPlainText(),
        }

    def save(self) -> None:
        try:
            values = self._values()
            if self.current_id:
                claim = self.manager.update(self.current_id, **values)
            else:
                name = values.pop("condition_name")
                claim = self.manager.create(name, **values)
            self.current_id = claim.claim_id
            self.current_suggestion_id = None
            for field_name, value in self._values().items():
                if field_name != "status" and str(value).strip():
                    self.field_values.record_confirmed(claim.claim_id, field_name, str(value))
            self.field_values.mark_downstream_stale(claim.claim_id, "Claim form was edited")
            self.refresh()
            self._select_claim(claim.claim_id)
            self.data_changed.emit()
        except Exception as exc:
            QMessageBox.warning(self, "Unable to save claim", str(exc))

    def delete(self) -> None:
        if not self.current_id:
            return
        if (
            QMessageBox.question(self, "Delete claim", "Delete this claimed condition?")
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.manager.delete(self.current_id)
        self.clear_editor()
        self.refresh()
        self.data_changed.emit()

    def move(self, offset: int) -> None:
        if not self.current_id:
            return
        self.manager.move(self.current_id, offset)
        self.refresh()

    def _load_claim(self, claim_id: str) -> None:
        claim = self.manager.get(claim_id)
        self.current_id = claim_id
        self.current_suggestion_id = None
        self.condition.setText(claim.condition_name)
        self.claim_type.setCurrentText(claim.claim_type)
        self.status.setCurrentText(claim.status)
        self.secondary_to.setText(claim.secondary_to)
        self.description.setPlainText(claim.description)
        self.service_event.setPlainText(claim.service_event)
        self.current_diagnosis.setPlainText(claim.current_diagnosis)
        self.symptoms.setPlainText(claim.symptoms)
        self.notes.setPlainText(claim.notes)
        self._refresh_pending()

    def _select_claim(self, claim_id: str | None) -> None:
        if not claim_id:
            return
        for row in range(self.table.rowCount()):
            if (
                self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) == claim_id
                and self.table.item(row, 0).data(Qt.ItemDataRole.UserRole + 1) == "claim"
            ):
                self.table.selectRow(row)
                return

    def _widget_text(self, field_name: str) -> str:
        widget = self.widgets[field_name]
        if isinstance(widget, QComboBox):
            return widget.currentText()
        if isinstance(widget, QLineEdit):
            return widget.text()
        return widget.toPlainText()

    def _set_placeholder(self, field_name: str, text: str) -> None:
        widget = self.widgets[field_name]
        if isinstance(widget, QLineEdit):
            widget.setPlaceholderText(text)
        elif isinstance(widget, QTextEdit):
            widget.setPlaceholderText(text)

    def _set_indicator(self, field_name: str, text: str, state: str) -> None:
        label = self.field_status[field_name]
        label.setText(f"{state.replace('_', ' ').title()}: {text}")
        label.setProperty("valueState", state)
        label.setToolTip(text)
        label.style().unpolish(label)
        label.style().polish(label)

    def _update_actions(self) -> None:
        available = bool(self.current_id or self.current_suggestion_id)
        pending = bool(
            self.current_suggestion_id
            or (self.current_id and self.field_values.pending(self.current_id))
        )
        for button in (
            self.review_pending_button,
            self.load_pending_button,
            self.load_high_button,
            self.reject_pending_button,
            self.view_sources_button,
        ):
            button.setEnabled(available and pending)
