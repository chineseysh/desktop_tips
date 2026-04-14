"""测试 database.py 的基础功能"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from database import TodoDatabase

DB_PATH = "test_todos.db"

def clean():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

def test_basic_crud():
    clean()
    db = TodoDatabase(DB_PATH)

    # 创建任务
    t1 = db.create_task("测试高优先级任务", "high", "备注1")
    t2 = db.create_task("测试中优先级任务", "medium", None)
    t3 = db.create_task("测试低优先级任务", "low")
    print(f"创建任务: {t1}, {t2}, {t3}")

    # 查询
    tasks = db.get_active_tasks()
    assert len(tasks) == 3, f"期望 3 个任务, 实际 {len(tasks)}"
    assert tasks[0]["content"] == "测试高优先级任务"
    print("✓ 查询和排序正常")

    # 更新
    db.update_task(t2, content="已修改的任务", priority="high")
    updated = db.get_task(t2)
    assert updated["content"] == "已修改的任务"
    assert updated["priority"] == "high"
    print("✓ 更新任务正常")

    # 删除
    db.delete_task(t3)
    tasks = db.get_active_tasks()
    assert len(tasks) == 2
    print("✓ 删除任务正常")

    db.close()
    print("test_basic_crud 通过\n")


def test_subtasks():
    clean()
    db = TodoDatabase(DB_PATH)

    parent = db.create_task("父任务", "high")
    sub1 = db.create_task("子任务1", "medium", parent_id=parent)
    sub2 = db.create_task("子任务2", "low", parent_id=parent)

    tasks = db.get_active_tasks()
    assert len(tasks) == 3
    print("✓ 创建子任务正常")

    # 删除父任务，递归删除子任务
    db.delete_task(parent)
    tasks = db.get_active_tasks()
    assert len(tasks) == 0
    print("✓ 递归删除子任务正常")

    db.close()
    print("test_subtasks 通过\n")


def test_toggle_completion():
    clean()
    db = TodoDatabase(DB_PATH)

    parent = db.create_task("父任务", "high")
    sub1 = db.create_task("子任务1", "medium", parent_id=parent)
    sub2 = db.create_task("子任务2", "low", parent_id=parent)

    # 完成父任务，级联子任务
    db.toggle_task(parent, completed=True)
    p = db.get_task(parent)
    s1 = db.get_task(sub1)
    s2 = db.get_task(sub2)
    assert p["completed_at"] is not None
    assert s1["completed_at"] is not None
    assert s2["completed_at"] is not None
    print("✓ 完成父任务级联子任务正常")

    # 取消父任务，子任务保持完成
    db.toggle_task(parent, completed=False)
    p = db.get_task(parent)
    s1 = db.get_task(sub1)
    s2 = db.get_task(sub2)
    assert p["completed_at"] is None
    assert s1["completed_at"] is not None
    assert s2["completed_at"] is not None
    print("✓ 取消父任务不级联子任务正常")

    db.close()
    print("test_toggle_completion 通过\n")


def test_auto_archive():
    clean()
    db = TodoDatabase(DB_PATH)

    # 手动插入一条 completed_at 为 10 天前的任务
    db.conn.execute("""
        INSERT INTO tasks (content, priority, completed_at)
        VALUES ('过期任务', 'medium', datetime('now', '-10 days'))
    """)
    db.conn.commit()

    archived = db.auto_archive(days=7)
    assert archived == 1, f"期望归档 1 个任务, 实际 {archived}"

    tasks = db.get_active_tasks()
    assert len(tasks) == 0
    archived_tasks = db.get_archived_tasks()
    assert len(archived_tasks) == 1
    assert archived_tasks[0]["is_archived"] == 1
    print("✓ 自动归档正常")

    db.close()
    print("test_auto_archive 通过\n")


def test_export():
    clean()
    db = TodoDatabase(DB_PATH)
    db.create_task("导出测试", "high", "测试备注")
    tasks = db.get_active_tasks()
    md = db.format_tasks_for_export(tasks)
    assert "导出测试" in md
    assert "高" in md
    print("✓ 导出 Markdown 正常")
    db.close()
    print("test_export 通过\n")


if __name__ == "__main__":
    test_basic_crud()
    test_subtasks()
    test_toggle_completion()
    test_auto_archive()
    test_export()
    clean()
    print("✅ 所有测试通过")
