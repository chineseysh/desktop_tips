import sqlite3
import threading
from datetime import datetime, timedelta


class TodoDatabase:
    def __init__(self, db_path="todos.db"):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._init_db()

    def _init_db(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                parent_id INTEGER,
                content TEXT NOT NULL,
                priority TEXT DEFAULT 'medium',
                note TEXT,
                created_at TIMESTAMP DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')),
                completed_at TIMESTAMP,
                is_archived BOOLEAN DEFAULT 0,
                archived_at TIMESTAMP,
                FOREIGN KEY (parent_id) REFERENCES tasks(id)
            )
        """)
        self.conn.commit()

    # ──────────── 上下文管理器 ────────────
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    # ──────────── 增 ────────────
    def create_task(self, content, priority="medium", note=None, parent_id=None):
        with self._lock:
            cur = self.conn.execute(
                "INSERT INTO tasks (content, priority, note, parent_id) VALUES (?, ?, ?, ?)",
                (content, priority, note, parent_id),
            )
            self.conn.commit()
            return cur.lastrowid

    # ──────────── 删 ────────────
    def delete_task(self, task_id):
        """物理删除任务，递归删除所有子任务"""
        with self._lock:
            self._delete_recursive(task_id)
            self.conn.commit()

    def _delete_recursive(self, task_id):
        children = self.conn.execute(
            "SELECT id FROM tasks WHERE parent_id = ?", (task_id,)
        ).fetchall()
        for child in children:
            self._delete_recursive(child["id"])
        self.conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    # ──────────── 改 ────────────
    def update_task(self, task_id, content=None, priority=None, note=None):
        fields = []
        values = []
        if content is not None:
            fields.append("content = ?")
            values.append(content)
        if priority is not None:
            fields.append("priority = ?")
            values.append(priority)
        if note is not None:
            fields.append("note = ?")
            values.append(note)
        if fields:
            values.append(task_id)
            with self._lock:
                self.conn.execute(
                    f"UPDATE tasks SET {', '.join(fields)} WHERE id = ?", values
                )
                self.conn.commit()

    # ──────────── 完成状态 ────────────
    def toggle_task(self, task_id, completed):
        """标记任务完成/取消。完成父任务时级联子任务，取消父任务时不级联"""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S") if completed else None
        with self._lock:
            self.conn.execute(
                "UPDATE tasks SET completed_at = ? WHERE id = ?", (now, task_id)
            )
            if completed:
                self._complete_children(task_id, now)
            self.conn.commit()

    def _complete_children(self, parent_id, timestamp):
        """使用递归 CTE 批量标记所有未完成的子任务为完成，已完成的子任务保持原有完成时间"""
        cte = """
            WITH RECURSIVE descendants(id) AS (
                SELECT id FROM tasks WHERE parent_id = ?
                UNION ALL
                SELECT t.id FROM tasks t
                INNER JOIN descendants d ON t.parent_id = d.id
            )
            UPDATE tasks SET completed_at = ? WHERE id IN descendants AND completed_at IS NULL
        """
        self.conn.execute(cte, (parent_id, timestamp))

    # ──────────── 查询 ────────────
    def get_children(self, task_id):
        """获取指定父任务下的所有直接子任务，按创建时间排序"""
        rows = self.conn.execute(
            "SELECT * FROM tasks WHERE parent_id = ? ORDER BY created_at ASC",
            (task_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_active_tasks(self):
        """获取未归档任务，按规则排序"""
        rows = self.conn.execute("""
            SELECT * FROM tasks
            WHERE is_archived = 0
            ORDER BY
                CASE WHEN completed_at IS NULL THEN 0 ELSE 1 END,
                CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 WHEN 'low' THEN 2 ELSE 3 END,
                created_at DESC
        """).fetchall()
        return [dict(r) for r in rows]

    def get_archived_tasks(self, month=None):
        """获取归档任务，支持按月筛选"""
        if month:
            rows = self.conn.execute("""
                SELECT * FROM tasks
                WHERE is_archived = 1 AND strftime('%Y-%m', archived_at) = ?
                ORDER BY archived_at DESC, created_at DESC
            """, (month,)).fetchall()
        else:
            rows = self.conn.execute("""
                SELECT * FROM tasks
                WHERE is_archived = 1
                ORDER BY archived_at DESC, created_at DESC
            """).fetchall()
        return [dict(r) for r in rows]

    def get_task(self, task_id):
        row = self.conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row) if row else None

    # ──────────── 归档 ────────────
    def auto_archive(self, days=7):
        """归档 completed_at 超过指定天数且所有子任务都已完成的任务组"""
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        candidates = self.conn.execute("""
            SELECT id FROM tasks
            WHERE parent_id IS NULL
              AND completed_at IS NOT NULL
              AND completed_at <= ?
              AND is_archived = 0
        """, (cutoff,)).fetchall()

        archived_count = 0
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            for task in candidates:
                task_id = task["id"]
                all_done = self._all_children_completed(task_id)
                if all_done:
                    self._archive_task_and_children(task_id, now)
                    archived_count += 1
            self.conn.commit()
        return archived_count

    def _all_children_completed(self, task_id):
        """使用递归 CTE 检查所有后代子任务是否都已完成"""
        row = self.conn.execute("""
            WITH RECURSIVE descendants(id, completed_at) AS (
                SELECT id, completed_at FROM tasks WHERE parent_id = ?
                UNION ALL
                SELECT t.id, t.completed_at FROM tasks t
                INNER JOIN descendants d ON t.parent_id = d.id
            )
            SELECT COUNT(*) as total,
                   SUM(CASE WHEN completed_at IS NOT NULL THEN 1 ELSE 0 END) as done
            FROM descendants
        """, (task_id,)).fetchone()
        # 没有子任务也算全部完成
        return row["total"] == 0 or row["total"] == row["done"]

    def _archive_task_and_children(self, task_id, archived_at):
        """使用递归 CTE 批量归档任务及其所有后代"""
        self.conn.execute("""
            WITH RECURSIVE descendants(id) AS (
                SELECT id FROM tasks WHERE id = ?
                UNION ALL
                SELECT t.id FROM tasks t
                INNER JOIN descendants d ON t.parent_id = d.id
            )
            UPDATE tasks SET is_archived = 1, archived_at = ? WHERE id IN descendants
        """, (task_id, archived_at))

    # ──────────── 归档月份 ────────────
    def get_archived_months(self):
        """获取所有有归档的月份"""
        rows = self.conn.execute("""
            SELECT DISTINCT strftime('%Y-%m', archived_at) as month
            FROM tasks
            WHERE is_archived = 1 AND archived_at IS NOT NULL
            ORDER BY month DESC
        """).fetchall()
        return [r["month"] for r in rows]

    # ──────────── 导出 ────────────
    @staticmethod
    def format_tasks_for_export(tasks):
        """将任务列表格式化为 Markdown 表格"""
        priority_map = {"high": "高", "medium": "中", "low": "低"}
        lines = ["| 优先级 | 内容 | 备注 | 创建时间 | 完成时间 |",
                 "|--------|------|------|----------|----------|"]
        for t in tasks:
            p = priority_map.get(t["priority"], t["priority"])
            content = t["content"]
            note = t.get("note") or ""
            created = t.get("created_at") or ""
            completed = t.get("completed_at") or "未完成"
            lines.append(f"| {p} | {content} | {note} | {created} | {completed} |")
        return "\n".join(lines)

    def close(self):
        self.conn.close()
