from database import TodoDatabase


class TaskNode:
    """单个任务节点，包含子节点列表"""

    def __init__(self, data: dict):
        self.data = data  # 数据库行 dict
        self.id = data["id"]
        self.children: list[TaskNode] = []
        self.expanded = True  # 子任务展开/收起状态

    @property
    def content(self):
        return self.data.get("content")

    @content.setter
    def content(self, val):
        self.data["content"] = val

    @property
    def priority(self):
        return self.data.get("priority", "medium")

    @priority.setter
    def priority(self, val):
        self.data["priority"] = val

    @property
    def note(self):
        return self.data.get("note")

    @note.setter
    def note(self, val):
        self.data["note"] = val

    @property
    def completed_at(self):
        return self.data.get("completed_at")

    @property
    def is_archived(self):
        return bool(self.data.get("is_archived", 0))

    @property
    def created_at(self):
        return self.data.get("created_at")

    def is_completed(self):
        return self.completed_at is not None

    # ─── 子任务统计 ───
    def child_count(self):
        """直接子任务数量"""
        return len(self.children)

    def completed_child_count(self):
        """只统计直接子节点中已完成的数量（用于 3.6 进度显示）"""
        return sum(1 for c in self.children if c.is_completed())

    def total_child_count(self):
        """递归统计所有后代子任务数量"""
        count = len(self.children)
        for c in self.children:
            count += c.total_child_count()
        return count

    def has_children(self):
        return len(self.children) > 0

    def all_children_completed(self):
        """检查所有后代子任务是否都已完成"""
        for c in self.children:
            if not c.is_completed():
                return False
            if not c.all_children_completed():
                return False
        return True

    def collect_all(self):
        """收集自身及所有后代为 dict 列表（先序遍历）"""
        result = [self.data]
        for c in self.children:
            result.extend(c.collect_all())
        return result


# 优先级排序权重
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _sort_key(node: TaskNode):
    """排序：未完成优先，同组内高优先级先，同优先级创建时间倒序"""
    return (
        1 if node.is_completed() else 0,
        PRIORITY_ORDER.get(node.priority, 3),
        -_ts(node.created_at),
    )


def _ts(ts_str):
    """时间字符串转可比较数值"""
    if not ts_str:
        return 0
    try:
        from datetime import datetime
        return datetime.fromisoformat(ts_str.replace(" ", "T")).timestamp()
    except Exception:
        return 0


class TaskTreeModel:
    """任务树模型：从数据库加载、构建树、提供 CRUD 接口"""

    def __init__(self, db: TodoDatabase):
        self.db = db
        self.roots: list[TaskNode] = []  # 根任务列表（未归档）
        self.archived: list[TaskNode] = []  # 归档任务列表

    # ─── 加载 ───
    def load(self):
        """从数据库加载所有任务并构建任务树，启动时自动归档"""
        self.db.auto_archive()
        # 加载未归档
        active_rows = self.db.get_active_tasks()
        self.roots = self._build_tree(active_rows)
        # 加载归档
        archived_rows = self.db.get_archived_tasks()
        self.archived = self._build_tree(archived_rows)

    def _build_tree(self, rows):
        """从扁平记录列表构建 TaskNode 树"""
        nodes: dict[int, TaskNode] = {}
        roots: list[TaskNode] = []

        # 第一遍：创建所有节点
        for row in rows:
            node = TaskNode(row)
            nodes[node.id] = node

        # 第二遍：建立父子关系
        for node in nodes.values():
            pid = node.data.get("parent_id")
            if pid is None or pid not in nodes:
                roots.append(node)
            else:
                nodes[pid].children.append(node)

        # 第三遍：排序（递归）
        for node in nodes.values():
            node.children.sort(key=_sort_key)
        roots.sort(key=_sort_key)

        return roots

    # ─── 查询 ───
    def find_node(self, node_id: int) -> TaskNode | None:
        """按 id 查找节点（遍历所有根节点）"""
        all_nodes = self.roots + self.archived
        return self._find_in_list(node_id, all_nodes)

    def _find_in_list(self, node_id, nodes):
        for node in nodes:
            if node.id == node_id:
                return node
            result = self._find_in_list(node_id, node.children)
            if result:
                return result
        return None

    def get_tasks(self):
        """获取当前视图的根任务列表"""
        return self.roots

    def get_archived_tasks(self):
        return self.archived

    # ─── 增 ───
    def add_task(self, content, priority="medium", note=None):
        """添加根任务，插入后重新排序"""
        task_id = self.db.create_task(content, priority, note)
        node = TaskNode(self.db.get_task(task_id))
        self.roots.append(node)
        self.roots.sort(key=_sort_key)
        return node

    def add_subtask(self, parent_id, content, priority="medium", note=None):
        """添加子任务"""
        task_id = self.db.create_task(content, priority, note, parent_id)
        node = TaskNode(self.db.get_task(task_id))
        parent = self.find_node(parent_id)
        if parent:
            parent.children.append(node)
            parent.expanded = True  # 添加子任务时自动展开
            parent.children.sort(key=_sort_key)
        return node

    # ─── 删 ───
    def delete_task(self, task_id):
        """删除任务及其所有子任务"""
        self.db.delete_task(task_id)
        # 从树中移除
        self._remove_from_list(task_id, self.roots)
        self._remove_from_list(task_id, self.archived)

    def _remove_from_list(self, task_id, nodes):
        for i, node in enumerate(nodes):
            if node.id == task_id:
                nodes.pop(i)
                return True
            if self._remove_from_list(task_id, node.children):
                return True
        return False

    def delete_subtask(self, task_id):
        """删除子任务（同 delete_task）"""
        self.delete_task(task_id)

    # ─── 改 ───
    def update_task(self, task_id, content=None, priority=None, note=None):
        """更新任务"""
        self.db.update_task(task_id, content, priority, note)
        node = self.find_node(task_id)
        if node:
            if content is not None:
                node.content = content
            if priority is not None:
                node.priority = priority
            if note is not None:
                node.note = note
            # 重新排序
            self._reorder_parent(task_id)

    def _reorder_parent(self, task_id):
        """重新排序父节点的子列表，如果 task_id 是根任务则排序 roots"""
        # 先检查是否是根任务
        for root in self.roots + self.archived:
            if root.id == task_id:
                if root in self.roots:
                    self.roots.sort(key=_sort_key)
                else:
                    self.archived.sort(key=_sort_key)
                return
        # 否则查找父节点
        for root in self.roots + self.archived:
            parent = self._find_parent(root, task_id)
            if parent:
                parent.children.sort(key=_sort_key)
                return

    def _find_parent(self, node, target_id):
        for child in node.children:
            if child.id == target_id:
                return node
            result = self._find_parent(child, target_id)
            if result:
                return result
        return None

    # ─── 完成状态 ───
    def toggle_task(self, task_id, completed):
        """切换完成状态，完成后重新排序"""
        self.db.toggle_task(task_id, completed)
        # 更新本地模型（递归同步所有后代）
        self._sync_node(task_id)
        # 重新排序
        self._reorder_parent(task_id)
        # 检查归档
        self.db.auto_archive()

    def _sync_node(self, task_id):
        """从数据库同步单个节点状态及其所有后代"""
        node = self.find_node(task_id)
        if node:
            node.data = self.db.get_task(task_id)
            self._sync_children(node)

    def _sync_children(self, node):
        """递归同步节点的所有后代"""
        for child in node.children:
            child.data = self.db.get_task(child.id)
            self._sync_children(child)

    # ─── 归档 ───
    def load_archived(self, month=None):
        """重新加载归档任务（支持按月筛选）"""
        archived_rows = self.db.get_archived_tasks(month)
        self.archived = self._build_tree(archived_rows)

    # ─── 导出 ───
    def export_current_tasks(self, tasks=None):
        """导出当前视图任务为 Markdown 表格"""
        if tasks is None:
            tasks = self.roots
        all_data = []
        for node in tasks:
            all_data.extend(node.collect_all())
        return self.db.format_tasks_for_export(all_data)

    # ─── 获取归档月份列表 ───
    def get_archived_months(self):
        """获取所有有归档的月份"""
        return self.db.get_archived_months()
