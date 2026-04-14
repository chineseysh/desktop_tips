import json
import os
import sys
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QComboBox, QScrollArea,
    QLabel, QMessageBox, QFrame, QSizePolicy,
    QSystemTrayIcon, QMenu, QDialog,
)
from PySide6.QtCore import Qt, Signal, QPoint, QRect
from PySide6.QtGui import QMouseEvent, QIcon, QPainter, QColor, QPixmap, QFontMetrics, QPen
from PySide6.QtWidgets import QStyleOptionButton, QStyle

from task_model import TaskTreeModel, TaskNode

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_config(cfg):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)


PRIORITY_COLORS = {
    "high": "#FF5757",
    "medium": "#FFB347",
    "low": "#77DD77",
}
PRIORITY_LABELS = {
    "high": "高",
    "medium": "中",
    "low": "低",
}

# ─── 自定义复选框 ───
_CHECK_MARK = None

def _get_check_mark():
    global _CHECK_MARK
    if _CHECK_MARK is None:
        _CHECK_MARK = QPixmap(16, 16)
        _CHECK_MARK.fill(Qt.transparent)
        p = QPainter(_CHECK_MARK)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(3, 8, 6, 11)
        p.drawLine(6, 11, 13, 4)
        p.end()
    return _CHECK_MARK


class CustomCheckBox(QFrame):
    """自定义圆形复选框，支持点击切换和对勾绘制"""
    checkedChanged = Signal(bool)

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self._checked = checked
        self.setFixedSize(22, 22)
        self.setCursor(Qt.PointingHandCursor)

    def isChecked(self):
        return self._checked

    def setChecked(self, val):
        if self._checked != val:
            self._checked = val
            self.checkedChanged.emit(val)
            self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._checked = not self._checked
            self.checkedChanged.emit(self._checked)
            self.update()
            event.accept()
        else:
            super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if self._checked:
            painter.setBrush(QColor(74, 144, 255))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(1, 1, 20, 20)
            # 绘制对勾
            painter.setPen(QPen(QColor(255, 255, 255), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawLine(5, 11, 9, 15)
            painter.drawLine(9, 15, 17, 6)
        else:
            painter.setBrush(QColor(255, 255, 255))
            painter.setPen(QPen(QColor(208, 215, 226), 2))
            painter.drawEllipse(1, 1, 20, 20)


def create_tray_icon():
    """生成托盘图标（SVG-based pixmap）"""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    # 背景圆形
    painter.setBrush(QColor(70, 130, 255))
    painter.setPen(Qt.NoPen)
    painter.drawEllipse(4, 4, 56, 56)
    # 对勾
    painter.setPen(QColor(255, 255, 255))
    pen = painter.pen()
    pen.setWidth(4)
    painter.setPen(pen)
    painter.drawLine(18, 34, 28, 44)
    painter.drawLine(28, 44, 46, 22)
    painter.end()
    return QIcon(pixmap)


class TaskItemWidget(QFrame):
    """单个任务/子任务的 UI 组件"""

    toggled = Signal(int, bool)  # task_id, completed
    deleted = Signal(int)
    edited = Signal(int)
    subtask_added = Signal(int)
    toggled_expanded = Signal(int)
    subtask_deleted = Signal(int)

    def __init__(self, node: TaskNode, parent=None, is_archived=False):
        super().__init__(parent)
        self.node = node
        self.is_archived = is_archived
        self.setObjectName("taskItem")
        self.setStyleSheet("""
            QFrame#taskItem {
                background: rgba(255, 255, 255, 0.7);
                border-radius: 8px;
                padding: 8px 10px;
                border: 1px solid rgba(232, 236, 240, 0.7);
            }
            QFrame#taskItem:hover {
                background: rgba(248, 249, 252, 0.8);
                border-color: rgba(208, 215, 226, 0.7);
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # 主行
        main_row = QHBoxLayout()
        main_row.setSpacing(8)

        # 展开/收起按钮（仅根任务且有子任务）
        self.expand_btn = None
        if node.has_children():
            self.expand_btn = QPushButton()
            self.expand_btn.setObjectName("expandBtn")
            self.expand_btn.setFixedSize(20, 20)
            self.expand_btn.setText("▼" if node.expanded else "▶")
            self.expand_btn.setStyleSheet(
                "QPushButton#expandBtn { background: transparent; color: #9CA3AF; border: none; font-size: 11px; }"
            )
            self.expand_btn.clicked.connect(self._on_toggle_expand)
            main_row.addWidget(self.expand_btn)

        # 自定义复选框
        self.cb = CustomCheckBox(checked=node.is_completed())
        if is_archived:
            self.cb.setEnabled(False)
        else:
            self.cb.checkedChanged.connect(self._on_toggle)
        main_row.addWidget(self.cb)

        # 优先级标识
        pri_label = QLabel(f"[{PRIORITY_LABELS.get(node.priority, '?')}]")
        pri_color = PRIORITY_COLORS.get(node.priority, "#333")
        pri_label.setStyleSheet(f"color: {pri_color}; font-weight: 700; font-size: 13px; min-width: 30px;")
        main_row.addWidget(pri_label)

        # 任务内容（双击编辑，SPEC 1.3）
        self.content_label = QLabel(node.content)
        self.content_label.setStyleSheet("color: #1F2937; font-size: 14px;")
        self.content_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        if node.is_completed():
            self.content_label.setStyleSheet("color: #9CA3AF; font-size: 14px; text-decoration: line-through;")
        self.content_label.setCursor(Qt.PointingHandCursor)
        self.content_label.mouseDoubleClickEvent = lambda e: self.edited.emit(node.id)
        main_row.addWidget(self.content_label)

        # 子任务进度
        if node.has_children():
            total = len(node.children)
            done = node.completed_child_count()
            prog_label = QLabel(f"{done}/{total}")
            prog_label.setStyleSheet("color: #9CA3AF; font-size: 12px; font-weight: 500; min-width: 28px;")
            main_row.addWidget(prog_label)

        # 创建时间
        time_label = QLabel(node.created_at or "")
        time_label.setStyleSheet("color: #9CA3AF; font-size: 11px; min-width: 110px;")
        main_row.addWidget(time_label)

        # 添加子任务按钮（仅根任务）
        self.add_sub_btn = None
        if is_archived is False:
            self.add_sub_btn = QPushButton("+")
            self.add_sub_btn.setFixedSize(22, 22)
            self.add_sub_btn.setStyleSheet(
                "QPushButton { background: #EEF2FF; color: #4A90FF; border: none; border-radius: 5px; font-size: 15px; font-weight: bold; }"
                "QPushButton:hover { background: #DBEAFE; }"
            )
            self.add_sub_btn.setToolTip("添加子任务")
            self.add_sub_btn.clicked.connect(lambda: self.subtask_added.emit(node.id))
            main_row.addWidget(self.add_sub_btn)

        # 编辑按钮
        if not is_archived:
            edit_btn = QPushButton("✎")
            edit_btn.setFixedSize(22, 22)
            edit_btn.setStyleSheet(
                "QPushButton { background: #EEF2FF; color: #6366F1; border: none; border-radius: 5px; font-size: 11px; }"
                "QPushButton:hover { background: #DBEAFE; }"
            )
            edit_btn.setToolTip("编辑")
            edit_btn.clicked.connect(lambda: self.edited.emit(node.id))
            main_row.addWidget(edit_btn)

            # 删除按钮
            del_btn = QPushButton("✕")
            del_btn.setFixedSize(22, 22)
            del_btn.setStyleSheet(
                "QPushButton { background: #FEE2E2; color: #EF4444; border: none; border-radius: 5px; font-size: 13px; }"
                "QPushButton:hover { background: #FECACA; }"
            )
            del_btn.setToolTip("删除")
            del_btn.clicked.connect(lambda: self.deleted.emit(node.id))
            main_row.addWidget(del_btn)

        layout.addLayout(main_row)

        # 备注显示
        if node.note:
            note_label = QLabel(f"📝 {node.note}")
            note_label.setStyleSheet("color: #9CA3AF; font-size: 12px; margin-left: 36px;")
            layout.addWidget(note_label)

        # 完成时间
        if node.is_completed():
            done_label = QLabel(f"完成: {node.completed_at}")
            done_label.setStyleSheet("color: #9CA3AF; font-size: 11px; margin-left: 36px;")
            layout.addWidget(done_label)

        # 子任务列表区域
        self.children_layout = QVBoxLayout()
        self.children_layout.setContentsMargins(28, 2, 4, 2)
        self.children_layout.setSpacing(4)

        self.children_widgets: list[QWidget] = []
        layout.addLayout(self.children_layout)

        self._render_children()

    def _render_children(self):
        """渲染子任务"""
        while self.children_layout.count():
            item = self.children_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.children_widgets.clear()

        if not self.node.expanded:
            return

        for child in self.node.children:
            child_widget = SubtaskItemWidget(child, self.is_archived)
            child_widget.toggled.connect(lambda tid, checked, cid=child.id: self.toggled.emit(cid, checked))
            child_widget.deleted.connect(lambda tid: self.subtask_deleted.emit(tid))
            child_widget.edited.connect(lambda tid: self.edited.emit(tid))
            self.children_layout.addWidget(child_widget)
            self.children_widgets.append(child_widget)

    def _on_toggle(self, state):
        self.toggled.emit(self.node.id, state)

    def _on_toggle_expand(self):
        self.node.expanded = not self.node.expanded
        if self.expand_btn:
            self.expand_btn.setText("▼" if self.node.expanded else "▶")
        self.toggled_expanded.emit(self.node.id)
        self._render_children()


class SubtaskItemWidget(QFrame):
    """子任务 UI 组件（缩进显示）"""

    toggled = Signal(int, bool)
    deleted = Signal(int)
    edited = Signal(int)

    def __init__(self, node: TaskNode, is_archived=False, parent=None):
        super().__init__(parent)
        self.node = node
        self.is_archived = is_archived
        self.setObjectName("subtaskItem")
        self.setStyleSheet("""
            QFrame#subtaskItem {
                background: rgba(248, 249, 252, 0.6);
                border-radius: 6px;
                padding: 4px 8px;
                border: 1px solid rgba(238, 240, 244, 0.6);
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        # 主行
        main_row = QHBoxLayout()
        main_row.setSpacing(6)

        # 自定义复选框
        self.cb = CustomCheckBox(checked=node.is_completed())
        if is_archived:
            self.cb.setEnabled(False)
        else:
            self.cb.checkedChanged.connect(self._on_toggle)
        main_row.addWidget(self.cb)

        # 内容（双击编辑）
        content_label = QLabel(node.content)
        if node.is_completed():
            content_label.setStyleSheet("color: #9CA3AF; font-size: 12px; text-decoration: line-through;")
        else:
            content_label.setStyleSheet("color: #4B5563; font-size: 12px;")
        content_label.setCursor(Qt.PointingHandCursor)
        content_label.mouseDoubleClickEvent = lambda e: self.edited.emit(node.id)
        main_row.addWidget(content_label, 1)

        # 时间
        time_label = QLabel(node.created_at or "")
        time_label.setStyleSheet("color: #9CA3AF; font-size: 10px; min-width: 110px;")
        main_row.addWidget(time_label)

        if not is_archived:
            edit_btn = QPushButton("✎")
            edit_btn.setFixedSize(18, 18)
            edit_btn.setStyleSheet(
                "QPushButton { background: rgba(238, 242, 255, 0.6); color: #6366F1; border: none; border-radius: 3px; font-size: 9px; }"
            )
            edit_btn.clicked.connect(lambda: self.edited.emit(node.id))
            main_row.addWidget(edit_btn)

            del_btn = QPushButton("✕")
            del_btn.setFixedSize(18, 18)
            del_btn.setStyleSheet(
                "QPushButton { background: rgba(254, 226, 226, 0.6); color: #EF4444; border: none; border-radius: 3px; font-size: 11px; }"
            )
            del_btn.clicked.connect(lambda: self.deleted.emit(node.id))
            main_row.addWidget(del_btn)

        layout.addLayout(main_row)

        # 备注显示
        if node.note:
            note_label = QLabel(f"📝 {node.note}")
            note_label.setStyleSheet("color: #9CA3AF; font-size: 11px; margin-left: 28px;")
            layout.addWidget(note_label)

        # 完成时间
        if node.is_completed():
            done_label = QLabel(f"完成: {node.completed_at}")
            done_label.setStyleSheet("color: #9CA3AF; font-size: 10px; margin-left: 28px;")
            layout.addWidget(done_label)

    def _on_toggle(self, state):
        self.toggled.emit(self.node.id, state)


class TodoWindow(QWidget):
    def __init__(self, model: TaskTreeModel):
        super().__init__()
        self.model = model
        self.current_tab = "active"  # active | archived
        self.tray_icon = None

        self._init_ui()
        self._init_tray()
        self._load_window_state()
        self._refresh_list()

    def _init_ui(self):
        # 无边框、置顶、允许调整大小
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        # 允许窗口大小调整
        self.setMouseTracking(True)
        self._resize_edge = None
        self._RESIZE_MARGIN = 6

        # 主背景 — 半透明（rgba 最后一个参数控制透明度，180≈70%不透明）
        self.setStyleSheet("""
            QWidget {
                background-color: rgba(255, 255, 255, 220);
                border-radius: 12px;
                color: #1F2937;
                font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
            }
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ─── 标题栏区域（可拖拽） ───
        title_bar = QFrame()
        title_bar.setObjectName("titleBar")
        title_bar.setStyleSheet("""
            QFrame#titleBar {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(102,126,234,0.92), stop:1 rgba(118,75,162,0.92));
                border-radius: 12px 12px 0 0;
                padding: 8px 12px;
            }
        """)
        title_layout = QHBoxLayout(title_bar)
        title_layout.setContentsMargins(12, 6, 12, 6)
        title_layout.setSpacing(6)

        # 应用标题
        app_title = QLabel("📋 待办事项")
        app_title.setStyleSheet("color: #FFFFFF; font-size: 15px; font-weight: 700; background: transparent;")
        title_layout.addWidget(app_title)

        title_layout.addStretch()

        # 最小化按钮
        min_btn = QPushButton("─")
        min_btn.setFixedSize(28, 22)
        min_btn.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.15); color: #fff; border: none; border-radius: 4px; font-size: 16px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.3); }"
        )
        min_btn.clicked.connect(self._minimize)
        title_layout.addWidget(min_btn)

        # 收起/展开按钮
        self.toggle_btn = QPushButton("收起 ▼")
        self.toggle_btn.setFixedHeight(22)
        self.toggle_btn.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.15); color: #fff; border: none; border-radius: 4px; font-size: 12px; padding: 0 10px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.3); }"
        )
        self.toggle_btn.clicked.connect(self._toggle_collapse)
        title_layout.addWidget(self.toggle_btn)

        main_layout.addWidget(title_bar)
        self.title_bar = title_bar  # 保存引用

        # ─── 内容区域 ───
        content_widget = QFrame()
        content_widget.setObjectName("contentWidget")
        content_widget.setStyleSheet("""
            QFrame#contentWidget {
                background: rgba(243, 244, 248, 0.5);
                border-radius: 0 0 12px 12px;
                padding: 8px 10px 10px 10px;
            }
        """)
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(6)

        # Tab 视图切换
        tab_row = QHBoxLayout()
        tab_row.setSpacing(4)
        self.tab_active = QPushButton("进行中")
        self.tab_archived = QPushButton("已归档")
        for btn in [self.tab_active, self.tab_archived]:
            btn.setFixedHeight(26)
            btn.setStyleSheet(
                "QPushButton { background: rgba(102,126,234,0.1); color: #667EEA; border: none; border-radius: 6px; font-size: 12px; font-weight: 600; padding: 0 12px; }"
                "QPushButton:hover { background: rgba(102,126,234,0.2); }"
            )
        self.tab_active.clicked.connect(lambda: self._switch_tab("active"))
        self.tab_archived.clicked.connect(lambda: self._switch_tab("archived"))
        tab_row.addWidget(self.tab_active)
        tab_row.addWidget(self.tab_archived)

        # 月份筛选
        self.month_filter = QComboBox()
        self.month_filter.setFixedHeight(26)
        self.month_filter.setStyleSheet(
            "QComboBox { background: rgba(255, 255, 255, 0.6); color: #4B5563; border: 1px solid rgba(229, 231, 235, 0.6); border-radius: 6px; padding: 0 6px; font-size: 12px; }"
            "QComboBox::drop-down { border: none; width: 20px; }"
            "QComboBox QAbstractItemView { background: #FFFFFF; color: #1F2937; border: 1px solid rgba(229, 231, 235, 0.6); border-radius: 6px; }"
        )
        self.month_filter.currentTextChanged.connect(self._on_month_changed)
        tab_row.addWidget(self.month_filter)

        tab_row.addStretch()
        content_layout.addLayout(tab_row)

        # 输入区域
        input_row = QHBoxLayout()
        input_row.setSpacing(6)

        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("输入任务内容...")
        self.input_field.setFixedHeight(34)
        self.input_field.setStyleSheet(
            "QLineEdit { background: rgba(255, 255, 255, 0.7); color: #1F2937; border: 1.5px solid rgba(229, 231, 235, 0.7); border-radius: 8px; padding: 0 12px; font-size: 13px; }"
            "QLineEdit:focus { border-color: rgba(102, 126, 234, 0.9); }"
            "QLineEdit::placeholder { color: #9CA3AF; }"
        )
        self.input_field.returnPressed.connect(self._add_task)
        input_row.addWidget(self.input_field, 4)

        self.priority_combo = QComboBox()
        self.priority_combo.addItems(["高", "中", "低"])
        self.priority_combo.setCurrentText("中")
        self.priority_combo.setFixedHeight(34)
        self.priority_combo.setFixedWidth(55)
        self.priority_combo.setStyleSheet(
            "QComboBox { background: rgba(255, 255, 255, 0.7); color: #1F2937; border: 1.5px solid rgba(229, 231, 235, 0.7); border-radius: 8px; padding: 0 6px; font-size: 12px; }"
            "QComboBox::drop-down { border: none; width: 20px; }"
            "QComboBox QAbstractItemView { background: #FFFFFF; color: #1F2937; border: 1px solid rgba(229, 231, 235, 0.7); border-radius: 6px; selection-background-color: rgba(102, 126, 234, 0.3); }"
        )
        input_row.addWidget(self.priority_combo)

        self.note_field = QLineEdit()
        self.note_field.setPlaceholderText("备注（可选）")
        self.note_field.setFixedHeight(34)
        self.note_field.setStyleSheet(
            "QLineEdit { background: rgba(255, 255, 255, 0.7); color: #1F2937; border: 1.5px solid rgba(229, 231, 235, 0.7); border-radius: 8px; padding: 0 12px; font-size: 13px; }"
            "QLineEdit:focus { border-color: rgba(102, 126, 234, 0.9); }"
        )
        input_row.addWidget(self.note_field, 3)

        add_btn = QPushButton("添加")
        add_btn.setFixedSize(60, 34)
        add_btn.setStyleSheet(
            "QPushButton { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(102,126,234,0.85), stop:1 rgba(118,75,162,0.85)); color: #fff; border: none; border-radius: 8px; font-size: 13px; font-weight: 600; }"
            "QPushButton:hover { opacity: 0.9; }"
        )
        add_btn.clicked.connect(self._add_task)
        input_row.addWidget(add_btn)

        content_layout.addLayout(input_row)

        # 分割线
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("background: #E5E7EB;")
        content_layout.addWidget(line)

        # 滚动区域
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setAttribute(Qt.WA_TranslucentBackground)
        self.scroll.viewport().setAttribute(Qt.WA_TranslucentBackground)
        self.scroll.viewport().setAutoFillBackground(False)
        self.scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        self.scroll.verticalScrollBar().setStyleSheet("""
            QScrollBar:vertical {
                background: transparent; width: 8px; border-radius: 4px; margin: 4px 0;
            }
            QScrollBar::handle:vertical {
                background: rgba(209, 213, 219, 0.6); border-radius: 4px; min-height: 20px;
            }
            QScrollBar::handle:vertical:hover { background: rgba(156, 163, 175, 0.8); }
            QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
        """)

        self.list_widget = QWidget()
        self.list_widget.setStyleSheet("background: transparent;")
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(6)
        self.list_layout.addStretch()

        self.scroll.setWidget(self.list_widget)
        self.scroll.setMinimumHeight(200)
        content_layout.addWidget(self.scroll, 1)

        # 收起状态时隐藏的区域
        self.collapsible_widgets = [self.tab_active, self.tab_archived, self.month_filter,
                                     self.input_field, self.priority_combo, self.note_field, add_btn,
                                     self.scroll, line]

        self.collapsed = False
        self._update_tab_style()

        main_layout.addWidget(content_widget)
        self.content_widget = content_widget  # 保存引用用于收起/展开

    def _init_tray(self):
        """初始化系统托盘图标"""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(create_tray_icon())
        self.tray_icon.setToolTip("待办事项")
        self.tray_icon.activated.connect(self._on_tray_activated)

        # 托盘菜单
        tray_menu = QMenu(self)
        tray_menu.setStyleSheet("""
            QMenu { background: #FFFFFF; color: #1F2937; border: 1px solid #E5E7EB; border-radius: 8px; padding: 4px; }
            QMenu::item { padding: 6px 20px; border-radius: 4px; }
            QMenu::item:selected { background: #EEF2FF; color: #667EEA; }
            QMenu::separator { background: #E5E7EB; height: 1px; margin: 4px 0; }
        """)
        tray_menu.addAction("📋 显示窗口", self._show_from_tray)
        tray_menu.addAction("📤 导出当前列表", self._export_tasks)
        tray_menu.addSeparator()
        tray_menu.addAction("✕ 退出", self._quit_app)
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self._show_from_tray()

    def _show_from_tray(self):
        self.showNormal()
        self.activateWindow()

    def _quit_app(self):
        self._save_window_state()
        QApplication.quit()

    def _btn_style(self, normal, hover):
        return (
            f"QPushButton {{ background: {normal}; color: #1F2937; border: none; border-radius: 4px; font-size: 13px; }}"
            f"QPushButton:hover {{ background: {hover}; }}"
        )

    def _minimize(self):
        self.showMinimized()

    def _toggle_collapse(self):
        self.collapsed = not self.collapsed
        # 收起时隐藏整个内容区域，只保留标题栏
        if self.collapsed:
            self.toggle_btn.setText("展开 ▲")
            self._saved_geometry = self.geometry()
            self.content_widget.setVisible(False)
            title_h = self.title_bar.height()
            self.setFixedHeight(title_h)
        else:
            self.toggle_btn.setText("收起 ▼")
            self.content_widget.setVisible(True)
            self.setFixedHeight(16777215)
            if hasattr(self, "_saved_geometry"):
                self.setGeometry(self._saved_geometry)

    def _switch_tab(self, tab):
        self.current_tab = tab
        self._update_tab_style()
        self._refresh_list()

    def _update_tab_style(self):
        active_style = (
            "QPushButton { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #667EEA, stop:1 #764BA2); "
            "color: #fff; border: none; border-radius: 6px; font-size: 12px; font-weight: 600; padding: 0 12px; }"
        )
        inactive_style = (
            "QPushButton { background: rgba(102,126,234,0.1); color: #667EEA; border: none; "
            "border-radius: 6px; font-size: 12px; font-weight: 600; padding: 0 12px; }"
            "QPushButton:hover { background: rgba(102,126,234,0.2); }"
        )
        if self.current_tab == "active":
            self.tab_active.setStyleSheet(active_style)
            self.tab_archived.setStyleSheet(inactive_style)
            self.month_filter.setVisible(False)
        else:
            self.tab_active.setStyleSheet(inactive_style)
            self.tab_archived.setStyleSheet(active_style)
            self.month_filter.setVisible(True)
            self._update_month_filter()

    def _update_month_filter(self):
        current = self.month_filter.currentText()
        self.month_filter.clear()
        self.month_filter.addItem("全部")
        for m in self.model.get_archived_months():
            self.month_filter.addItem(m)
        if current:
            idx = self.month_filter.findText(current)
            if idx >= 0:
                self.month_filter.setCurrentIndex(idx)

    def _on_month_changed(self, month):
        m = None if month == "全部" else month
        self.model.load_archived(m)
        self._refresh_list()

    def _add_task(self):
        content = self.input_field.text().strip()
        if not content:
            return
        priority_map = {"高": "high", "中": "medium", "低": "low"}
        priority = priority_map.get(self.priority_combo.currentText(), "medium")
        note = self.note_field.text().strip() or None
        self.model.add_task(content, priority, note)
        self.input_field.clear()
        self.note_field.clear()
        self._refresh_list()

    def _refresh_list(self):
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if self.current_tab == "active":
            tasks = self.model.get_tasks()
            is_archived = False
        else:
            tasks = self.model.get_archived_tasks()
            is_archived = True

        for node in tasks:
            item = TaskItemWidget(node, is_archived=is_archived)
            item.toggled.connect(self._on_toggle_task)
            item.deleted.connect(self._on_delete_task)
            item.edited.connect(self._on_edit_task)
            item.subtask_added.connect(self._on_add_subtask)
            item.toggled_expanded.connect(self._on_toggle_expand)
            item.subtask_deleted.connect(self._on_delete_task)
            self.list_layout.insertWidget(self.list_layout.count() - 1, item)

    def _on_toggle_task(self, task_id, completed):
        self.model.toggle_task(task_id, completed)
        self._refresh_list()

    def _on_delete_task(self, task_id):
        reply = QMessageBox.question(self, "确认删除", "确定要删除这个任务吗？",
                                      QMessageBox.Yes | QMessageBox.No)
        if reply == QMessageBox.Yes:
            self.model.delete_task(task_id)
            self._refresh_list()

    def _on_edit_task(self, task_id):
        node = self.model.find_node(task_id)
        if not node:
            return
        self._show_edit_dialog(node)

    def _show_edit_dialog(self, node):
        dialog = QDialog(self, Qt.FramelessWindowHint)
        dialog.setAttribute(Qt.WA_TranslucentBackground)
        dialog.setStyleSheet("""
            QDialog {
                background: rgba(255, 255, 255, 0.85);
                border-radius: 12px;
                border: 1px solid rgba(229, 231, 235, 0.8);
            }
        """)
        dialog.setMinimumWidth(400)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        title = QLabel("编辑任务")
        title.setStyleSheet("color: #1F2937; font-size: 16px; font-weight: 700;")
        layout.addWidget(title)

        content_edit = QLineEdit(node.content)
        content_edit.setStyleSheet(
            "QLineEdit { background: rgba(255, 255, 255, 0.8); color: #1F2937; border: 1.5px solid rgba(229, 231, 235, 0.8); border-radius: 8px; padding: 6px 12px; }"
            "QLineEdit:focus { border-color: #667EEA; }"
        )
        layout.addWidget(content_edit)

        priority_combo = QComboBox()
        priority_combo.addItems(["高", "中", "低"])
        reverse_map = {"high": "高", "medium": "中", "low": "低"}
        priority_combo.setCurrentText(reverse_map.get(node.priority, "中"))
        priority_combo.setStyleSheet(
            "QComboBox { background: rgba(255, 255, 255, 0.8); color: #1F2937; border: 1.5px solid rgba(229, 231, 235, 0.8); border-radius: 8px; padding: 6px 10px; }"
            "QComboBox::drop-down { border: none; width: 20px; }"
            "QComboBox QAbstractItemView { background: #FFFFFF; color: #1F2937; border: 1px solid rgba(229, 231, 235, 0.8); border-radius: 6px; selection-background-color: rgba(102, 126, 234, 0.3); }"
        )
        layout.addWidget(priority_combo)

        note_edit = QLineEdit(node.note or "")
        note_edit.setPlaceholderText("备注（可选）")
        note_edit.setStyleSheet(
            "QLineEdit { background: rgba(255, 255, 255, 0.8); color: #1F2937; border: 1.5px solid rgba(229, 231, 235, 0.8); border-radius: 8px; padding: 6px 12px; }"
            "QLineEdit:focus { border-color: #667EEA; }"
        )
        layout.addWidget(note_edit)

        btn_row = QHBoxLayout()
        save_btn = QPushButton("保存")
        save_btn.setFixedHeight(32)
        save_btn.setStyleSheet(
            "QPushButton { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #667EEA, stop:1 #764BA2); color: #fff; border: none; border-radius: 8px; font-weight: 600; }"
        )
        save_btn.clicked.connect(lambda: self._save_edit(node, content_edit, priority_combo, note_edit, dialog))
        btn_row.addWidget(save_btn)

        cancel_btn = QPushButton("取消")
        cancel_btn.setFixedHeight(32)
        cancel_btn.setStyleSheet(
            "QPushButton { background: #F3F4F6; color: #4B5563; border: none; border-radius: 8px; }"
            "QPushButton:hover { background: #E5E7EB; }"
        )
        cancel_btn.clicked.connect(dialog.reject)
        btn_row.addWidget(cancel_btn)

        layout.addLayout(btn_row)
        # 居中显示在主窗口上
        geo = self.geometry()
        drect = dialog.rect()
        dialog.move(geo.x() + (geo.width() - 400) // 2, geo.y() + (geo.height() - drect.height()) // 2)
        dialog.exec()

    def _save_edit(self, node, content_edit, priority_combo, note_edit, dialog):
        content = content_edit.text().strip()
        if not content:
            QMessageBox.warning(dialog, "提示", "内容不能为空")
            return
        priority_map = {"高": "high", "中": "medium", "低": "low"}
        priority = priority_map.get(priority_combo.currentText(), "medium")
        note = note_edit.text().strip() or None
        self.model.update_task(node.id, content, priority, note)
        dialog.close()
        self._refresh_list()

    def _on_add_subtask(self, parent_id):
        dialog = QDialog(self, Qt.FramelessWindowHint)
        dialog.setAttribute(Qt.WA_TranslucentBackground)
        dialog.setStyleSheet("""
            QDialog {
                background: rgba(255, 255, 255, 0.85);
                border-radius: 12px;
                border: 1px solid rgba(229, 231, 235, 0.8);
            }
        """)
        dialog.setMinimumWidth(350)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        title = QLabel("添加子任务")
        title.setStyleSheet("color: #1F2937; font-size: 16px; font-weight: 700;")
        layout.addWidget(title)

        content_edit = QLineEdit()
        content_edit.setPlaceholderText("子任务内容")
        content_edit.setStyleSheet(
            "QLineEdit { background: rgba(255, 255, 255, 0.8); color: #1F2937; border: 1.5px solid rgba(229, 231, 235, 0.8); border-radius: 8px; padding: 6px 12px; }"
            "QLineEdit:focus { border-color: #667EEA; }"
        )
        layout.addWidget(content_edit)

        priority_combo = QComboBox()
        priority_combo.addItems(["高", "中", "低"])
        priority_combo.setCurrentText("中")
        priority_combo.setStyleSheet(
            "QComboBox { background: rgba(255, 255, 255, 0.8); color: #1F2937; border: 1.5px solid rgba(229, 231, 235, 0.8); border-radius: 8px; padding: 6px 10px; }"
            "QComboBox::drop-down { border: none; width: 20px; }"
            "QComboBox QAbstractItemView { background: #FFFFFF; color: #1F2937; border: 1px solid rgba(229, 231, 235, 0.8); border-radius: 6px; selection-background-color: rgba(102, 126, 234, 0.3); }"
        )
        layout.addWidget(priority_combo)

        note_edit = QLineEdit()
        note_edit.setPlaceholderText("备注（可选）")
        note_edit.setStyleSheet(
            "QLineEdit { background: rgba(255, 255, 255, 0.8); color: #1F2937; border: 1.5px solid rgba(229, 231, 235, 0.8); border-radius: 8px; padding: 6px 12px; }"
            "QLineEdit:focus { border-color: #667EEA; }"
        )
        layout.addWidget(note_edit)

        btn_row = QHBoxLayout()
        save_btn = QPushButton("添加")
        save_btn.setFixedHeight(32)
        save_btn.setStyleSheet(
            "QPushButton { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #667EEA, stop:1 #764BA2); color: #fff; border: none; border-radius: 8px; font-weight: 600; }"
        )
        save_btn.clicked.connect(lambda: self._save_subtask(parent_id, content_edit, priority_combo, note_edit, dialog))
        btn_row.addWidget(save_btn)

        cancel_btn = QPushButton("取消")
        cancel_btn.setFixedHeight(32)
        cancel_btn.setStyleSheet(
            "QPushButton { background: #F3F4F6; color: #4B5563; border: none; border-radius: 8px; }"
            "QPushButton:hover { background: #E5E7EB; }"
        )
        cancel_btn.clicked.connect(dialog.reject)
        btn_row.addWidget(cancel_btn)

        layout.addLayout(btn_row)
        # Enter 快捷添加
        content_edit.returnPressed.connect(save_btn.click)
        # 居中显示在主窗口上
        geo = self.geometry()
        drect = dialog.rect()
        dialog.move(geo.x() + (geo.width() - 350) // 2, geo.y() + (geo.height() - drect.height()) // 2)
        dialog.exec()

    def _save_subtask(self, parent_id, content_edit, priority_combo, note_edit, dialog):
        content = content_edit.text().strip()
        if not content:
            QMessageBox.warning(dialog, "提示", "内容不能为空")
            return
        priority_map = {"高": "high", "中": "medium", "低": "low"}
        priority = priority_map.get(priority_combo.currentText(), "medium")
        note = note_edit.text().strip() or None
        self.model.add_subtask(parent_id, content, priority, note)
        dialog.close()
        self._refresh_list()

    def _on_toggle_expand(self, task_id):
        self._refresh_list()

    # ─── 拖拽移动 + 边缘缩放 ───
    def _get_resize_edge(self, pos):
        """判断鼠标位置对应的缩放边缘"""
        rect = self.rect()
        x, y = pos.x(), pos.y()
        m = self._RESIZE_MARGIN

        left = x < m
        right = x > rect.width() - m
        top = y < m
        bottom = y > rect.height() - m

        if top and left:
            return Qt.TopLeftCorner
        elif top and right:
            return Qt.TopRightCorner
        elif bottom and left:
            return Qt.BottomLeftCorner
        elif bottom and right:
            return Qt.BottomRightCorner
        elif top:
            return Qt.TopEdge
        elif bottom:
            return Qt.BottomEdge
        elif left:
            return Qt.LeftEdge
        elif right:
            return Qt.RightEdge
        return None

    def _set_resize_cursor(self, edge):
        """设置缩放光标"""
        cursor_map = {
            Qt.TopLeftCorner: Qt.SizeFDiagCursor,
            Qt.TopRightCorner: Qt.SizeBDiagCursor,
            Qt.BottomLeftCorner: Qt.SizeBDiagCursor,
            Qt.BottomRightCorner: Qt.SizeFDiagCursor,
            Qt.TopEdge: Qt.SizeVerCursor,
            Qt.BottomEdge: Qt.SizeVerCursor,
            Qt.LeftEdge: Qt.SizeHorCursor,
            Qt.RightEdge: Qt.SizeHorCursor,
        }
        self.setCursor(cursor_map.get(edge, Qt.ArrowCursor))

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            self._resize_edge = self._get_resize_edge(event.position().toPoint())
            if self._resize_edge:
                # 开始边缘缩放
                event.accept()
            else:
                # 拖拽移动窗口
                self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        pos = event.position().toPoint()

        if event.buttons() == Qt.LeftButton:
            if self._resize_edge:
                # 缩放窗口
                geo = self.geometry()
                gpos = event.globalPosition().toPoint()
                if self._resize_edge in (Qt.LeftEdge, Qt.TopLeftCorner, Qt.BottomLeftCorner):
                    dx = gpos.x() - geo.left()
                    new_x = geo.left() + dx
                    new_w = max(self.minimumWidth(), geo.width() - dx)
                    geo.setX(new_x)
                    geo.setWidth(new_w)
                if self._resize_edge in (Qt.RightEdge, Qt.TopRightCorner, Qt.BottomRightCorner):
                    new_w = max(self.minimumWidth(), gpos.x() - geo.left())
                    geo.setWidth(new_w)
                if self._resize_edge in (Qt.TopEdge, Qt.TopLeftCorner, Qt.TopRightCorner):
                    dy = gpos.y() - geo.top()
                    new_y = geo.top() + dy
                    new_h = max(self.minimumHeight(), geo.height() - dy)
                    geo.setY(new_y)
                    geo.setHeight(new_h)
                if self._resize_edge in (Qt.BottomEdge, Qt.BottomLeftCorner, Qt.BottomRightCorner):
                    new_h = max(self.minimumHeight(), gpos.y() - geo.top())
                    geo.setHeight(new_h)
                self.setGeometry(geo)
                event.accept()
            elif hasattr(self, "_drag_pos"):
                self.move(event.globalPosition().toPoint() - self._drag_pos)
                event.accept()
            else:
                super().mouseMoveEvent(event)
        else:
            # 未按下鼠标：更新光标
            edge = self._get_resize_edge(pos)
            self._set_resize_cursor(edge)
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if hasattr(self, "_drag_pos"):
            del self._drag_pos
        self._resize_edge = None
        self.unsetCursor()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        """双击标题栏最大化/还原（仅标题栏区域）"""
        pos = event.position().toPoint()
        if pos.y() <= self.title_bar.height():
            if self.isMaximized():
                self.showNormal()
            else:
                self.showMaximized()
        super().mouseDoubleClickEvent(event)

    # ─── 右键菜单 ───
    def contextMenuEvent(self, event):
        menu = self._build_context_menu()
        menu.exec(event.globalPos())

    def _build_context_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background: #FFFFFF; color: #1F2937;
                border: 1px solid #E5E7EB; border-radius: 8px; padding: 4px;
            }
            QMenu::item { padding: 6px 20px; border-radius: 4px; }
            QMenu::item:selected { background: #EEF2FF; color: #667EEA; }
            QMenu::separator { background: #E5E7EB; height: 1px; margin: 4px 0; }
        """)
        menu.addAction("📋 显示窗口", self._show_from_tray)
        menu.addAction("📤 导出当前列表", self._export_tasks)
        menu.addSeparator()
        menu.addAction("✕ 退出", self._quit_app)
        return menu

    def _export_tasks(self):
        if self.current_tab == "active":
            tasks = self.model.get_tasks()
        else:
            tasks = self.model.get_archived_tasks()
        md = self.model.export_current_tasks(tasks)
        clipboard = QApplication.clipboard()
        clipboard.setText(md)
        QMessageBox.information(self, "导出成功", "已复制到剪贴板，可直接粘贴到文档中。")

    # ─── 窗口位置记忆 ───
    def _load_window_state(self):
        cfg = load_config()
        if "window" in cfg:
            w = cfg["window"]
            self.setGeometry(w.get("x", 200), w.get("y", 200),
                             w.get("width", 500), w.get("height", 600))
        else:
            screen = QApplication.primaryScreen().geometry()
            w, h = 500, 600
            self.setGeometry((screen.width() - w) // 2, (screen.height() - h) // 2, w, h)

    def _save_window_state(self):
        g = self.geometry()
        cfg = load_config()
        cfg["window"] = {"x": g.x(), "y": g.y(), "width": g.width(), "height": g.height()}
        save_config(cfg)

    def closeEvent(self, event):
        self._save_window_state()
        super().closeEvent(event)
