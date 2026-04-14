"""测试 task_model.py 的功能"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from database import TodoDatabase
from task_model import TaskTreeModel

DB_PATH = "test_taskmodel.db"

def clean():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

def test_build_tree():
    clean()
    db = TodoDatabase(DB_PATH)
    model = TaskTreeModel(db)

    # 创建根任务和子任务
    p1 = db.create_task("根任务1", "high")
    s1 = db.create_task("子任务1-1", "medium", parent_id=p1)
    s2 = db.create_task("子任务1-2", "low", parent_id=p1)
    p2 = db.create_task("根任务2", "low")

    model.load()
    roots = model.get_tasks()
    assert len(roots) == 2, f"期望 2 个根任务, 实际 {len(roots)}"

    # 找根任务1，验证子任务
    node1 = model.find_node(p1)
    assert node1 is not None
    assert len(node1.children) == 2
    print("[OK] 树形结构构建正确")

    db.close()
    clean()
    print("test_build_tree 通过\n")


def test_add_delete_update():
    clean()
    db = TodoDatabase(DB_PATH)
    model = TaskTreeModel(db)

    node = model.add_task("新任务", "high", "测试备注")
    assert node.content == "新任务"
    assert len(model.get_tasks()) == 1
    print("[OK] 添加任务正常")

    model.update_task(node.id, content="已修改", priority="low")
    updated = model.find_node(node.id)
    assert updated.content == "已修改"
    assert updated.priority == "low"
    print("[OK] 更新任务正常")

    model.delete_task(node.id)
    assert len(model.get_tasks()) == 0
    print("[OK] 删除任务正常")

    db.close()
    clean()
    print("test_add_delete_update 通过\n")


def test_subtask_operations():
    clean()
    db = TodoDatabase(DB_PATH)
    model = TaskTreeModel(db)

    parent = model.add_task("父任务", "high")
    model.add_subtask(parent.id, "子任务A", "medium")
    model.add_subtask(parent.id, "子任务B", "low")

    node = model.find_node(parent.id)
    assert len(node.children) == 2
    assert node.expanded  # 添加子任务时自动展开
    print("[OK] 添加子任务正常")

    child_id = node.children[0].id
    model.delete_subtask(child_id)
    node = model.find_node(parent.id)
    assert len(node.children) == 1
    print("[OK] 删除子任务正常，父任务保留")

    db.close()
    clean()
    print("test_subtask_operations 通过\n")


def test_toggle_and_archive():
    clean()
    db = TodoDatabase(DB_PATH)
    model = TaskTreeModel(db)

    parent = model.add_task("待归档任务", "medium")
    model.add_subtask(parent.id, "子A", "low")
    model.add_subtask(parent.id, "子B", "low")

    # 完成父任务（级联子任务）
    model.toggle_task(parent.id, completed=True)
    node = model.find_node(parent.id)
    assert node.is_completed()
    for c in node.children:
        assert c.is_completed()
    print("[OK] 级联完成正常")

    db.close()
    clean()
    print("test_toggle_and_archive 通过\n")


def test_export():
    clean()
    db = TodoDatabase(DB_PATH)
    model = TaskTreeModel(db)

    model.add_task("导出任务1", "high", "备注1")
    model.add_task("导出任务2", "low")

    md = model.export_current_tasks()
    assert "导出任务1" in md
    assert "导出任务2" in md
    assert "高" in md
    print("[OK] 导出功能正常")

    db.close()
    clean()
    print("test_export 通过\n")


def test_archived_months():
    clean()
    db = TodoDatabase(DB_PATH)
    model = TaskTreeModel(db)

    # 手动插入归档数据
    db.conn.execute("""
        INSERT INTO tasks (content, is_archived, archived_at)
        VALUES ('归档任务', 1, '2026-03-01 10:00:00')
    """)
    db.conn.commit()

    months = model.get_archived_months()
    assert "2026-03" in months
    print("[OK] 归档月份列表正确")

    db.close()
    clean()
    print("test_archived_months 通过\n")


if __name__ == "__main__":
    test_build_tree()
    test_add_delete_update()
    test_subtask_operations()
    test_toggle_and_archive()
    test_export()
    test_archived_months()
    print("ALL task_model tests passed")
