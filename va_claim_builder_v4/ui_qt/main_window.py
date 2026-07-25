from __future__ import annotations

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QSizePolicy,
    QStackedWidget,
    QStatusBar,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from core.jobs import JobManager
from core.maintenance import MaintenanceError, ProjectMaintenance
from core.projects import AppPaths, ProjectInfo
from core.resources import documentation_path
from core.settings import SettingsManager
from core.version import FULL_NAME
from ui_qt.claims_page import ClaimsPage
from ui_qt.dashboard_page import DashboardPage, WorkflowStatusPanel, WorkflowStatusService
from ui_qt.dbq_page import DBQPage
from ui_qt.documents_page import DocumentsPage
from ui_qt.evidence_page import EvidencePage
from ui_qt.intake_review_page import IntakeReviewPage
from ui_qt.nexus_page import NexusPage
from ui_qt.ocr_page import OCRPage
from ui_qt.optimizer_page import OptimizerPage
from ui_qt.rating_strategy_page import RatingStrategyPage
from ui_qt.settings_page import SettingsPage
from ui_qt.statements_page import StatementsPage
from ui_qt.submission_page import SubmissionPage
from ui_qt.timeline_page import TimelinePage


class ResponsiveStackedWidget(QStackedWidget):
    """Prevents hidden pages from imposing their aggregate minimum size."""

    def minimumSizeHint(self) -> QSize:
        return QSize(520, 420)

    def sizeHint(self) -> QSize:
        return QSize(1040, 720)


class MainWindow(QMainWindow):
    WORKSPACE_GROUPS = (
        ("PROJECT", (
            ("Dashboard", "dashboard"),
            ("Documents", "documents"),
            ("OCR and Extraction", "ocr"),
            ("Intake Review", "intake"),
        )),
        ("CLAIM DEVELOPMENT", (
            ("Claims", "claims"),
            ("Evidence", "evidence"),
            ("Medical Timeline", "timeline"),
            ("Nexus Letters", "nexus"),
            ("Buddy and Witness Statements", "statements"),
            ("DBQ Assistant", "dbq"),
        )),
        ("ANALYSIS", (
            ("Rating Strategy", "rating"),
            ("Claim Optimizer", "optimizer"),
        )),
        ("OUTPUT", (("Submission Builder", "submission"),)),
        ("SYSTEM", (
            ("Project Validation", "validate"),
            ("Backup and Restore", "backup"),
            ("Settings", "settings"),
            ("Diagnostics", "diagnostics"),
            ("Help", "help"),
        )),
    )

    def __init__(self, project: ProjectInfo) -> None:
        super().__init__()
        self.project = project
        self.maintenance = ProjectMaintenance(project)
        self.settings_manager = SettingsManager(
            AppPaths(root=project.root.parent.parent).ensure()
        )
        self.app_settings = self.settings_manager.load_app_settings()
        self.setWindowTitle(f"{FULL_NAME} — {project.name}")
        self.setMinimumSize(880, 600)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.dashboard_page = DashboardPage(project)
        self.documents_page = DocumentsPage(project)
        self.intake_review_page = IntakeReviewPage(project)
        self.ocr_page = OCRPage(project)
        self.claims_page = ClaimsPage(project)
        self.evidence_page = EvidencePage(project)
        self.timeline_page = TimelinePage(project)
        self.nexus_page = NexusPage(project)
        self.statements_page = StatementsPage(project)
        self.dbq_page = DBQPage(project)
        self.rating_strategy_page = RatingStrategyPage(project)
        self.optimizer_page = OptimizerPage(project)
        self.submission_page = SubmissionPage(project)
        self.settings_page = SettingsPage()
        self.pages: dict[str, QWidget] = {
            "dashboard": self.dashboard_page,
            "documents": self.documents_page,
            "ocr": self.ocr_page,
            "intake": self.intake_review_page,
            "claims": self.claims_page,
            "evidence": self.evidence_page,
            "timeline": self.timeline_page,
            "nexus": self.nexus_page,
            "statements": self.statements_page,
            "dbq": self.dbq_page,
            "rating": self.rating_strategy_page,
            "optimizer": self.optimizer_page,
            "submission": self.submission_page,
            "settings": self.settings_page,
        }
        self.stack = ResponsiveStackedWidget()
        self.stack.setObjectName("workspace_stack")
        self.stack.setMinimumSize(0, 0)
        for page in self.pages.values():
            page.setMinimumSize(0, 0)
            page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            self.stack.addWidget(page)
        self.setCentralWidget(self.stack)

        self._build_navigation()
        self._build_workflow_toolbar()
        self._build_workflow_status()
        self._build_menus()

        self.documents_page.automation_finished.connect(self._refresh_workspace)
        self.intake_review_page.automation_finished.connect(self._refresh_workspace)
        self.claims_page.data_changed.connect(self._refresh_workspace)
        self.dashboard_page.action_requested.connect(self._dashboard_action)
        self.settings_page.settings_saved.connect(self._settings_saved)

        status = QStatusBar()
        status.showMessage(f"Project loaded: {project.name}")
        self.setStatusBar(status)
        self._restore_layout()
        initial = str(self.app_settings.get("last_workspace") or "dashboard")
        self.navigate(initial if initial in self.pages else "dashboard")
        self._state_timer = QTimer(self)
        self._state_timer.timeout.connect(self._update_workflow_state)
        self._state_timer.start(1500)
        self._update_workflow_state()

    def _build_navigation(self) -> None:
        self.navigation = QTreeWidget()
        self.navigation.setObjectName("workspace_navigation")
        self.navigation.setHeaderHidden(True)
        self.navigation.setRootIsDecorated(True)
        self.navigation.setIndentation(14)
        self.navigation.setAccessibleName("VA Claim Builder workspace navigation")
        self.navigation.setToolTip("Choose a workspace. Use arrow keys and Enter for keyboard navigation.")
        self.navigation.itemActivated.connect(self._navigation_activated)
        self.navigation.itemClicked.connect(self._navigation_activated)
        self.navigation_items: dict[str, QTreeWidgetItem] = {}
        for group_name, entries in self.WORKSPACE_GROUPS:
            group = QTreeWidgetItem([group_name])
            group.setFlags(group.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            font = group.font(0)
            font.setBold(True)
            group.setFont(0, font)
            self.navigation.addTopLevelItem(group)
            for label, key in entries:
                item = QTreeWidgetItem([label])
                item.setData(0, Qt.ItemDataRole.UserRole, key)
                item.setToolTip(0, f"Open {label}")
                group.addChild(item)
                self.navigation_items[key] = item
            group.setExpanded(True)
        self.navigation_dock = QDockWidget("Workspaces", self)
        self.navigation_dock.setObjectName("workspace_navigation_dock")
        self.navigation_dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea)
        self.navigation_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )
        self.navigation_dock.setWidget(self.navigation)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.navigation_dock)
        self.navigation_dock.resize(int(self.app_settings.get("navigation_width") or 245), 700)
        self.set_navigation_collapsed(
            bool(self.app_settings.get("navigation_collapsed", False))
        )

    def _build_workflow_toolbar(self) -> None:
        toolbar = QToolBar("Claim Workflow", self)
        toolbar.setObjectName("workflow_task_bar")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)
        definitions = (
            ("import", "Import Documents", "Import records and automatically process them.", self._import_documents),
            ("process", "Process New Documents", "Process imported or interrupted documents only.", self._process_new_documents),
            ("ocr", "Reprocess OCR", "Open OCR review and process failed or low-quality pages.", self._reprocess_ocr),
            ("extract", "Extract and Populate Data", "Run local extraction and refresh affected forms.", self._extract_and_populate),
            ("load", "Load Pending Data Into Current Form", "Review and load pending values without overwriting confirmed data.", self._load_pending_current_form),
            ("review", "Review Extracted Data", "Open the centralized intake review workspace.", lambda: self.navigate("intake")),
            ("timeline", "Rebuild Medical Timeline", "Re-run local extraction and refresh timeline suggestions.", self._rebuild_timeline),
            ("refresh", "Refresh Current Workspace", "Refresh the active form and its pending values.", self.refresh_current_workspace),
            ("validate", "Validate Project", "Run local integrity validation and safe repair options.", self._validate_project),
            ("submission", "Generate Submission", "Open Submission Builder for validation and generation.", lambda: self.navigate("submission")),
            ("cancel", "Cancel Active Task", "Request safe cancellation of the active task.", self._cancel_active_task),
        )
        self.workflow_actions: dict[str, QAction] = {}
        for key, label, tooltip, slot in definitions:
            action = QAction(label, self)
            action.setObjectName(f"workflow_{key}_action")
            action.setToolTip(tooltip)
            action.triggered.connect(slot)
            toolbar.addAction(action)
            self.workflow_actions[key] = action
        toolbar.addSeparator()
        self.pending_badge = QLabel("Pending review: 0")
        self.pending_badge.setObjectName("pending_review_badge")
        self.pending_badge.setAccessibleName("Pending review count")
        self.task_progress = QProgressBar()
        self.task_progress.setObjectName("workflow_task_progress")
        self.task_progress.setMaximumWidth(150)
        self.task_progress.setTextVisible(True)
        self.task_progress.setValue(0)
        toolbar.addWidget(self.pending_badge)
        toolbar.addWidget(self.task_progress)
        self.workflow_toolbar = toolbar

    def _build_workflow_status(self) -> None:
        self.workflow_status_panel = WorkflowStatusPanel(self.project)
        self.workflow_status_panel.workspace_requested.connect(self.navigate)
        self.workflow_status_dock = QDockWidget("Workflow Status", self)
        self.workflow_status_dock.setObjectName("workflow_status_dock")
        self.workflow_status_dock.setAllowedAreas(
            Qt.DockWidgetArea.RightDockWidgetArea | Qt.DockWidgetArea.BottomDockWidgetArea
        )
        self.workflow_status_dock.setWidget(self.workflow_status_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.workflow_status_dock)
        self.workflow_status_dock.setVisible(
            bool(self.app_settings.get("workflow_status_visible", True))
        )

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("File")
        import_action = QAction("Import Documents…", self)
        import_action.setShortcut("Ctrl+I")
        import_action.triggered.connect(self._import_documents)
        file_menu.addAction(import_action)

        project_menu = self.menuBar().addMenu("Project")
        refresh_action = QAction("Refresh Current Workspace", self)
        refresh_action.setShortcut("F5")
        refresh_action.triggered.connect(self.refresh_current_workspace)
        project_menu.addAction(refresh_action)
        project_info_action = QAction("Project Information", self)
        project_info_action.triggered.connect(self._show_project_information)
        project_menu.addAction(project_info_action)
        reset_layout = QAction("Reset Window Layout", self)
        reset_layout.setShortcut("Ctrl+Shift+0")
        reset_layout.triggered.connect(self.reset_window_layout)
        project_menu.addAction(reset_layout)
        collapse_navigation = QAction("Collapse / Expand Navigation", self)
        collapse_navigation.setShortcut("Ctrl+Shift+N")
        collapse_navigation.triggered.connect(self.toggle_navigation)
        project_menu.addAction(collapse_navigation)
        project_menu.addSeparator()
        backup_action = QAction("Create Backup…", self)
        backup_action.setShortcut("Ctrl+B")
        backup_action.triggered.connect(self._create_backup)
        project_menu.addAction(backup_action)
        restore_action = QAction("Restore Backup…", self)
        restore_action.triggered.connect(self._restore_backup)
        project_menu.addAction(restore_action)
        validate_action = QAction("Validate and Repair Project…", self)
        validate_action.triggered.connect(self._validate_project)
        project_menu.addAction(validate_action)
        diagnostics_action = QAction("Export Diagnostic Bundle…", self)
        diagnostics_action.triggered.connect(self._export_diagnostics)
        project_menu.addAction(diagnostics_action)

        settings_menu = self.menuBar().addMenu("Settings")
        settings_action = QAction("AI, Privacy, and Automation Settings", self)
        settings_action.triggered.connect(lambda: self.navigate("settings"))
        settings_menu.addAction(settings_action)
        status_action = self.workflow_status_dock.toggleViewAction()
        status_action.setText("Show Workflow Status")
        settings_menu.addAction(status_action)

        help_menu = self.menuBar().addMenu("Help")
        privacy_action = QAction("Privacy Summary", self)
        privacy_action.triggered.connect(self._show_privacy)
        help_menu.addAction(privacy_action)
        guide_action = QAction("User Guide", self)
        guide_action.setShortcut("F1")
        guide_action.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(documentation_path())))
        )
        help_menu.addAction(guide_action)
        about_action = QAction("About", self)
        about_action.triggered.connect(
            lambda: QMessageBox.about(
                self,
                "About VA Claim Builder",
                f"{FULL_NAME}\nRelease Candidate software for local testing.",
            )
        )
        help_menu.addAction(about_action)

    @property
    def current_workspace(self) -> str:
        widget = self.stack.currentWidget()
        return next((key for key, page in self.pages.items() if page is widget), "dashboard")

    @property
    def workspace_names(self) -> list[str]:
        return list(self.pages)

    def navigate(self, workspace: str) -> None:
        if workspace == "validate":
            self._validate_project()
            return
        if workspace == "backup":
            self._create_backup()
            return
        if workspace == "diagnostics":
            self._export_diagnostics()
            return
        if workspace == "help":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(documentation_path())))
            return
        page = self.pages.get(workspace)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        item = self.navigation_items.get(workspace)
        if item:
            self.navigation.setCurrentItem(item)
        self.app_settings["last_workspace"] = workspace
        self._update_action_enablement()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            refresh()

    def _navigation_activated(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if key:
            self.navigate(str(key))

    def set_navigation_collapsed(self, collapsed: bool) -> None:
        self.navigation_collapsed = bool(collapsed)
        self.navigation.setHeaderHidden(True)
        if collapsed:
            self.navigation_dock.setMinimumWidth(56)
            self.navigation_dock.setMaximumWidth(72)
            for item in self.navigation_items.values():
                item.setToolTip(0, item.text(0))
            self.navigation_dock.setWindowTitle("Nav")
        else:
            self.navigation_dock.setMinimumWidth(180)
            self.navigation_dock.setMaximumWidth(420)
            self.navigation_dock.setWindowTitle("Workspaces")
        self.app_settings["navigation_collapsed"] = collapsed

    def toggle_navigation(self) -> None:
        self.set_navigation_collapsed(not self.navigation_collapsed)

    def _import_documents(self) -> None:
        self.navigate("documents")
        self.documents_page._add_documents()

    def _process_new_documents(self) -> None:
        self.navigate("intake")
        ids = self.intake_review_page._document_ids(
            {"imported", "queued", "needs reanalysis", "stale", "failed"}
        )
        self.intake_review_page._run(ids, force=False)
        self._update_workflow_state()

    def _extract_and_populate(self) -> None:
        self.navigate("intake")
        ids = [
            document.document_id
            for document in self.intake_review_page.documents.list_documents()
        ]
        self.intake_review_page._run(ids, force=True)
        self.statusBar().showMessage(
            "Extracting local data; affected forms will refresh when processing completes."
        )

    def _reprocess_ocr(self) -> None:
        self.navigate("ocr")
        candidates = []
        for document in self.ocr_page.documents.list_documents():
            pages = self.ocr_page.ocr.list_pages(document.document_id)
            if not pages or any(
                page.state in {"unreadable_after_retry", "partial_text", "user_review_required"}
                for page in pages
            ):
                candidates.append(document.document_id)
        self.ocr_page._checked_ids.update(candidates)
        self.ocr_page.refresh()
        if candidates:
            self.ocr_page._run_checked(True)
        else:
            self.statusBar().showMessage("No failed or low-quality OCR pages require reprocessing.", 4000)

    def _load_pending_current_form(self) -> None:
        page = self.stack.currentWidget()
        loader = getattr(page, "load_pending_values", None)
        if callable(loader):
            loader()
            self._refresh_workspace()
            return
        target = {
            "nexus": "claims",
            "statements": "claims",
            "timeline": "claims",
            "dbq": "claims",
        }.get(self.current_workspace)
        if target:
            self.navigate(target)
            self.statusBar().showMessage(
                "Select the related claim, then review and load its pending source values.",
                5000,
            )
        else:
            QMessageBox.information(
                self,
                "Load Pending Data",
                "The current workspace has no selected form that can receive pending values.",
            )

    def _rebuild_timeline(self) -> None:
        self._extract_and_populate()
        self.statusBar().showMessage(
            "Rebuilding local timeline suggestions from project documents."
        )

    def _cancel_active_task(self) -> None:
        cancelled = 0
        for page in (
            self.documents_page,
            self.intake_review_page,
            self.ocr_page,
            self.evidence_page,
            self.timeline_page,
            self.nexus_page,
            self.dbq_page,
            self.rating_strategy_page,
            self.optimizer_page,
            self.submission_page,
        ):
            worker = getattr(page, "worker", None) or getattr(page, "_worker", None)
            if worker is not None and hasattr(worker, "cancel"):
                worker.cancel()
                cancelled += 1
        self.statusBar().showMessage(
            f"Cancellation requested for {cancelled} active task(s).", 5000
        )

    def _dashboard_action(self, action: str) -> None:
        {
            "import": self._import_documents,
            "process": self._process_new_documents,
            "review": lambda: self.navigate("intake"),
            "claims": lambda: self.navigate("claims"),
            "submission": lambda: self.navigate("submission"),
        }.get(action, lambda: None)()

    def refresh_current_workspace(self) -> None:
        page = self.stack.currentWidget()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            refresh()
        self._update_workflow_state()
        self.statusBar().showMessage("Current workspace refreshed", 3000)

    def _refresh_workspace(self) -> None:
        for page in self.pages.values():
            refresh = getattr(page, "refresh", None)
            if callable(refresh):
                refresh()
        self._update_workflow_state()
        self.statusBar().showMessage(
            "Processing complete; forms and pending values refreshed.", 4000
        )

    def _update_workflow_state(self) -> None:
        counts = WorkflowStatusService(self.project).counts()
        pending = (
            counts.pending_claims
            + counts.pending_fields
            + counts.pending_timeline
            + counts.pending_nexus
            + counts.pending_buddy
            + counts.evidence_review
        )
        self.pending_badge.setText(f"Pending review: {pending}")
        active = JobManager(self.project).list(limit=100)
        running = [job for job in active if job.status in {"queued", "running", "cancelling"}]
        if running:
            job = running[0]
            self.task_progress.setRange(0, 100)
            self.task_progress.setValue(job.progress)
            self.task_progress.setFormat(f"{job.job_type.replace('_', ' ')} %p%")
        else:
            self.task_progress.setRange(0, 100)
            self.task_progress.setValue(0)
            self.task_progress.setFormat("Ready")
        self.workflow_status_panel.refresh()
        self.dashboard_page.refresh()
        self._update_action_enablement()

    def _update_action_enablement(self) -> None:
        active_jobs = any(
            job.status in {"queued", "running", "cancelling"}
            for job in JobManager(self.project).list(limit=100)
        )
        counts = WorkflowStatusService(self.project).counts()
        self.workflow_actions["process"].setEnabled(
            not active_jobs and counts.awaiting_extraction > 0
        )
        self.workflow_actions["extract"].setEnabled(not active_jobs and counts.documents > 0)
        self.workflow_actions["ocr"].setEnabled(not active_jobs and counts.documents > 0)
        self.workflow_actions["cancel"].setEnabled(active_jobs)
        self.workflow_actions["load"].setEnabled(
            self.current_workspace == "claims" and counts.pending_fields + counts.pending_claims > 0
        )
        self.workflow_actions["timeline"].setEnabled(not active_jobs and counts.documents > 0)

    def _settings_saved(self) -> None:
        self.statusBar().showMessage("AI, privacy, and automation settings saved", 3000)

    def _restore_layout(self) -> None:
        geometry = str(self.app_settings.get("window_geometry") or "")
        restored = False
        if geometry:
            try:
                restored = self.restoreGeometry(QByteArray.fromBase64(geometry.encode("ascii")))
            except Exception:
                restored = False
        if not restored or not self._geometry_on_screen():
            self._apply_safe_default_geometry()
        if bool(self.app_settings.get("window_maximized", False)):
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

    def _geometry_on_screen(self) -> bool:
        frame = self.frameGeometry()
        return any(
            frame.intersects(screen.availableGeometry())
            for screen in QApplication.screens()
        )

    def _apply_safe_default_geometry(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            self.resize(1180, 760)
            return
        available = screen.availableGeometry()
        width = min(1180, max(self.minimumWidth(), int(available.width() * .90)))
        height = min(760, max(self.minimumHeight(), int(available.height() * .88)))
        self.resize(width, height)
        self.move(
            available.x() + max(0, (available.width() - width) // 2),
            available.y() + max(0, (available.height() - height) // 2),
        )

    def reset_window_layout(self) -> None:
        self.setWindowState(Qt.WindowState.WindowNoState)
        self.set_navigation_collapsed(False)
        self.navigation_dock.setVisible(True)
        self.workflow_status_dock.setVisible(True)
        self._apply_safe_default_geometry()
        self.app_settings["window_geometry"] = ""
        self.app_settings["window_maximized"] = False
        self.app_settings["last_workspace"] = "dashboard"
        self.navigate("dashboard")
        self.settings_manager.save_app_settings(self.app_settings)
        self.statusBar().showMessage("Window layout reset", 3000)

    def _save_layout(self) -> None:
        self.app_settings.update({
            "window_geometry": bytes(self.saveGeometry().toBase64()).decode("ascii"),
            "window_maximized": self.isMaximized(),
            "last_workspace": self.current_workspace,
            "navigation_collapsed": self.navigation_collapsed,
            "navigation_width": self.navigation_dock.width(),
            "workflow_status_visible": self.workflow_status_dock.isVisible(),
        })
        self.settings_manager.save_app_settings(self.app_settings)

    def _show_project_information(self) -> None:
        QMessageBox.information(
            self,
            "Project Information",
            (
                f"Name: {self.project.name}\n"
                f"Project ID: {self.project.project_id}\n"
                f"Location: {self.project.root}\n"
                f"Created: {self.project.created_at}"
            ),
        )

    def _create_backup(self) -> None:
        destination = QFileDialog.getExistingDirectory(self, "Choose Backup Folder")
        if not destination:
            return
        try:
            path = self.maintenance.create_backup(destination)
            QMessageBox.information(
                self, "Backup Complete", f"Validated backup created at:\n{path}"
            )
        except MaintenanceError as exc:
            QMessageBox.critical(
                self, "Backup Failed", f"The project was not changed.\n\n{exc}"
            )

    def _restore_backup(self) -> None:
        archive, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Backup",
            filter="VA Claim Builder Backup (*.vcbbackup.zip *.zip)",
        )
        if not archive:
            return
        destination = QFileDialog.getExistingDirectory(
            self, "Choose Parent Folder for Restored Project"
        )
        if not destination:
            return
        try:
            preview = self.maintenance.restore_preview(archive)
            from pathlib import Path
            target = str(Path(destination) / f"{preview['project_name']}-restored")
            if (
                QMessageBox.question(
                    self,
                    "Restore Backup",
                    f"Restore {preview['file_count']} files into:\n{target}?",
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
            restored = self.maintenance.restore(archive, target)
            QMessageBox.information(
                self,
                "Restore Complete",
                f"Restored project: {restored.root}\nOpen it from the welcome screen.",
            )
        except MaintenanceError as exc:
            QMessageBox.critical(
                self,
                "Restore Failed",
                f"No existing project was overwritten.\n\n{exc}",
            )

    def _validate_project(self) -> None:
        issues = self.maintenance.validate_project()
        if not issues:
            QMessageBox.information(
                self, "Project Validation", "No integrity problems were found."
            )
            return
        details = "\n".join(
            f"[{item['level'].upper()}] {item['message']}" for item in issues
        )
        repairable = any(item.get("repairable") for item in issues)
        if (
            repairable
            and QMessageBox.question(
                self, "Project Validation", details + "\n\nApply safe repairs?"
            )
            == QMessageBox.StandardButton.Yes
        ):
            actions = self.maintenance.repair_safe()
            QMessageBox.information(
                self, "Repair Complete", "\n".join(actions) or "No repairs were needed."
            )
        else:
            QMessageBox.warning(self, "Project Validation", details)

    def _export_diagnostics(self) -> None:
        destination, _ = QFileDialog.getSaveFileName(
            self,
            "Export Diagnostic Bundle",
            "va-claim-builder-diagnostics.json",
            "JSON (*.json)",
        )
        if destination:
            path = self.maintenance.export_diagnostics(destination)
            QMessageBox.information(
                self, "Diagnostics Exported", f"Sanitized diagnostics saved to:\n{path}"
            )

    def _show_privacy(self) -> None:
        QMessageBox.information(
            self,
            "Privacy Summary",
            "Projects, logs, backups, and temporary files remain local. Cloud AI is used "
            "only when configured; Local-only mode prevents cloud calls. Redaction reduces "
            "identifiers but cannot guarantee anonymity. Diagnostics exclude evidence text "
            "and credentials.",
        )

    def closeEvent(self, event) -> None:
        active = [
            job for job in JobManager(self.project).list(limit=200)
            if job.status in {"queued", "running", "cancelling"}
        ]
        if active and (
            QMessageBox.question(
                self,
                "Active Work",
                f"{len(active)} background job(s) are active. Cancel safely and close?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            event.ignore()
            return
        self._save_layout()
        self._cancel_active_task()
        JobManager(self.project).recover_interrupted()
        event.accept()
