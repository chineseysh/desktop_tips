import sys
import os

from PySide6.QtWidgets import QApplication

from database import TodoDatabase
from task_model import TaskTreeModel
from todo_window import TodoWindow


def main():
    app = QApplication(sys.argv)

    db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "todos.db")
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
