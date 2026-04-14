import sys
import os

from PySide6.QtWidgets import QApplication

from database import TodoDatabase
from task_model import TaskTreeModel
from todo_window import TodoWindow


def main():
    app = QApplication(sys.argv)

    if getattr(sys, 'frozen', False):
        # PyInstaller --onefile: 数据库放在 exe 同级目录
        base_dir = os.path.dirname(sys.executable)
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(base_dir, "todos.db")
    db = TodoDatabase(db_path)

    model = TaskTreeModel(db)
    model.load()

    window = TodoWindow(model)
    window.show()

    exit_code = app.exec()
    db.close()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
