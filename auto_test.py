"""Automated GUI test for the todo app - comprehensive testing"""
import time
import subprocess
import sys
import os
import ctypes

import pyautogui
import mss

pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0.3

SCREENSHOTS_DIR = os.path.join(os.path.dirname(__file__), "test_screenshots")
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

LOG = []
FAIL_COUNT = 0
PASS_COUNT = 0

def log(msg):
    print(f"[TEST] {msg}")
    LOG.append(msg)

def fail(msg):
    global FAIL_COUNT
    FAIL_COUNT += 1
    log(f"FAIL: {msg}")

def passed(msg):
    global PASS_COUNT
    PASS_COUNT += 1
    log(f"PASS: {msg}")

def screenshot(name):
    path = os.path.join(SCREENSHOTS_DIR, f"{name}.png")
    with mss.mss() as sct:
        sct.shot(output=path)
    return path

def click_at(x, y, label=""):
    pyautogui.moveTo(x, y, duration=0.15)
    pyautogui.click(x, y)
    time.sleep(0.5)
    log(f"  Clicked at ({x}, {y}) - {label}")

def type_text(text):
    pyautogui.write(text, interval=0.05)
    time.sleep(0.3)
    log(f"  Typed: '{text}'")

def press_key(key, times=1):
    for _ in range(times):
        pyautogui.press(key)
    time.sleep(0.3)
    log(f"  Pressed {key}")

def wait(seconds):
    time.sleep(seconds)

def find_app_window():
    """Find the todo app window on screen by color matching"""
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        img = sct.grab(monitor)
        # The app window has a gradient purple title bar
        # Look for the unique gradient colors
        target_r, target_g, target_b = 102, 126, 234  # #667EEA
        tolerance = 30

        for y in range(0, img.height, 5):
            for x in range(0, img.width, 5):
                pixel = img.pixels[y][x]
                if abs(pixel[0] - target_r) < tolerance and \
                   abs(pixel[1] - target_g) < tolerance and \
                   abs(pixel[2] - target_b) < tolerance:
                    return x, y
        return None, None

def get_app_center():
    """Estimate app window position by scanning for the title bar gradient"""
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        img = sct.grab(monitor)
        # Scan for the distinctive purple gradient color
        # Start from top-left looking for the app
        points = []
        for y in range(0, min(img.height, 800), 3):
            for x in range(0, img.width, 3):
                pixel = img.pixels[y][x]
                # Look for the purple gradient start color
                if 80 < pixel[0] < 130 and 100 < pixel[1] < 160 and 200 < pixel[2] < 255:
                    points.append((x, y))

        if not points:
            # Try with wider tolerance
            for y in range(0, min(img.height, 800), 3):
                for x in range(0, img.width, 3):
                    pixel = img.pixels[y][x]
                    if 60 < pixel[0] < 160 and 60 < pixel[1] < 180 and 180 < pixel[2] < 255:
                        points.append((x, y))

        if points:
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            center_x = (min(xs) + max(xs)) // 2
            center_y = (min(ys) + max(ys)) // 2
            return center_x, center_y, min(ys), max(ys), min(xs), max(xs)
    return None, None, None, None, None, None

def main():
    log("=== Starting Comprehensive Automated GUI Test ===\n")

    # Step 1: Launch the app
    log("Step 1: Launching app...")
    proc = subprocess.Popen(
        [sys.executable, os.path.join(os.path.dirname(__file__), "main.py")],
        cwd=os.path.dirname(__file__)
    )
    wait(2)

    cx, cy, top, bottom, left, right = get_app_center()
    if cx is None:
        fail("Could not locate app window!")
        proc.kill()
        return

    app_w = right - left
    app_h = bottom - top
    log(f"  App window detected: center=({cx},{cy}), bounds=({left},{top})-({right},{bottom}), size={app_w}x{app_h}")
    screenshot("01_app_launched")

    # ─── Test 1: Add a task ───
    log("\n--- Test 1: Add a task ---")
    # Input field is ~60% from top, click it
    input_y = top + int(app_h * 0.18)
    input_x = left + int(app_w * 0.25)
    click_at(input_x, input_y, "Task input field")
    type_text("Test Task 1")
    # Click Add button (right side)
    add_btn_x = left + int(app_w * 0.92)
    add_btn_y = top + int(app_h * 0.18)
    click_at(add_btn_x, add_btn_y, "Add button")
    screenshot("01_added_task")

    # ─── Test 2: Add another task with high priority ───
    log("\n--- Test 2: Add high priority task ---")
    click_at(input_x, input_y, "Task input field")
    type_text("Important Task")
    click_at(add_btn_x, add_btn_y, "Add button")
    screenshot("02_added_priority_task")

    # ─── Test 3: Toggle checkbox ───
    log("\n--- Test 3: Toggle checkbox ---")
    # Click checkbox of first task (left side of task row)
    task_y = top + int(app_h * 0.35)
    cb_x = left + int(app_w * 0.08)
    click_at(cb_x, task_y, "Checkbox of first task")
    screenshot("03_checkbox_toggled")
    passed("Checkbox clicked")

    # ─── Test 4: Click edit button ───
    log("\n--- Test 4: Edit task ---")
    # Find edit button (pencil icon, after the task row)
    edit_x = left + int(app_w * 0.80)
    edit_y = top + int(app_h * 0.35)
    click_at(edit_x, edit_y, "Edit button")
    wait(1)
    screenshot("04_edit_dialog")

    # Check if edit dialog appeared (look for "编辑任务" text color)
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        img = sct.grab(monitor)
        # Look for white dialog background that covers the center
        has_white = False
        for dy in range(-50, 50, 5):
            for dx in range(-50, 50, 5):
                if 0 <= cy+dy < img.height and 0 <= cx+dx < img.width:
                    p = img.pixels[cy+dy][cx+dx]
                    if p[0] > 240 and p[1] > 240 and p[2] > 240:
                        has_white = True
                        break
        if has_white:
            passed("Edit dialog appears to be open")
        else:
            fail("Edit dialog may not have opened - screenshot shows no white dialog")

    # Click cancel
    cancel_x = left + int(app_w * 0.75)
    cancel_y = top + int(app_h * 0.55)
    click_at(cancel_x, cancel_y, "Cancel button in dialog")
    wait(0.5)

    # ─── Test 5: Add subtask ───
    log("\n--- Test 5: Add subtask ---")
    subtask_x = left + int(app_w * 0.72)
    subtask_y = top + int(app_h * 0.35)
    click_at(subtask_x, subtask_y, "Add subtask button (+)")
    wait(1)
    screenshot("05_subtask_dialog")

    # Check for subtask dialog
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        img = sct.grab(monitor)
        has_white = False
        for dy in range(-30, 30, 5):
            for dx in range(-30, 30, 5):
                if 0 <= cy+dy < img.height and 0 <= cx+dx < img.width:
                    p = img.pixels[cy+dy][cx+dx]
                    if p[0] > 240 and p[1] > 240 and p[2] > 240:
                        has_white = True
                        break
        if has_white:
            passed("Subtask dialog appears to be open")
        else:
            fail("Subtask dialog may not have opened")

    cancel_x = left + int(app_w * 0.75)
    cancel_y = top + int(app_h * 0.55)
    click_at(cancel_x, cancel_y, "Cancel in subtask dialog")
    wait(0.5)

    # ─── Test 6: Verify checkbox rendering ───
    log("\n--- Test 6: Check checkbox visual ---")
    # Screenshot the checkbox area
    cb_area = (cb_x - 20, task_y - 20, cb_x + 30, task_y + 30)
    with mss.mss() as sct:
        region = sct.grab(cb_area)
        path = os.path.join(SCREENSHOTS_DIR, "06_checkbox_closeup.png")
        sct.save(path)
    # Check if the checkbox area is blue (checked state)
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        img = sct.grab(monitor)
        # Sample the checkbox area
        is_blue = False
        blue_count = 0
        for dy in range(-8, 8, 2):
            for dx in range(-8, 8, 2):
                px, py = cb_x + dx, task_y + dy
                if 0 <= py < img.height and 0 <= px < img.width:
                    p = img.pixels[py][px]
                    # Check for blue #4A90FF
                    if p[2] > 200 and p[0] < 120:
                        blue_count += 1
        if blue_count > 10:
            passed(f"Checkbox appears blue (checked): {blue_count} blue pixels")
        else:
            fail(f"Checkbox does not appear blue: only {blue_count} blue pixels detected")

    # ─── Summary ───
    log(f"\n=== Test Summary ===")
    log(f"Passed: {PASS_COUNT}")
    log(f"Failed: {FAIL_COUNT}")
    log(f"Screenshots saved to: {SCREENSHOTS_DIR}")

    # Kill the app
    proc.kill()
    proc.wait()

    summary = "\n".join(LOG)
    report_path = os.path.join(SCREENSHOTS_DIR, "test_report.txt")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(summary)
    print(f"\nFull report: {report_path}")

if __name__ == "__main__":
    main()
