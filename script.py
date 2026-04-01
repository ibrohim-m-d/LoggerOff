import time
import threading
import pynput.mouse as mouse
import pynput.keyboard as keyboard
import subprocess
import os
import requests
from datetime import datetime
import pytz
import socket
from PIL import ImageGrab

import psutil
import win32gui
import win32process
import win32con
from dotenv import load_dotenv

load_dotenv()

AGENT_APP_PATH = r"C:\Users\user\AppData\Local\PowerNOWAgent\ChaseData - Agent.exe"
AGENT_EXE_NAME = "ChaseData - Agent.exe"
INACTIVITY_TIMEOUT = 300  # 5 minutes

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = int(os.getenv("TELEGRAM_CHAT_ID"))


def now_str():
    return datetime.now(pytz.timezone("America/New_York")).strftime("%Y-%m-%d %H:%M:%S")


class AgentActivityMonitor:
    def __init__(self):
        self.last_activity_time = time.time()
        self.monitoring = True
        self.pc_name = socket.gethostname()

        self.keyboard_listener = keyboard.Listener(on_press=self.on_activity)
        self.mouse_listener = mouse.Listener(on_click=self.on_activity)
        self.keyboard_listener.start()
        self.mouse_listener.start()

        threading.Thread(target=self.monitor_inactivity, daemon=True).start()

    # -------- ACTIVITY DETECTION --------
    def on_activity(self, *args):
        self.last_activity_time = time.time()

    # -------- PROCESS CHECKS --------
    def find_agent_processes(self):
        procs = []
        for p in psutil.process_iter(["pid", "name", "exe"]):
            try:
                name = (p.info.get("name") or "").lower()
                exe = (p.info.get("exe") or "").lower()
                if name == AGENT_EXE_NAME.lower() or os.path.basename(exe) == AGENT_EXE_NAME.lower():
                    procs.append(p)
            except:
                continue
        return procs

    def is_app_running(self):
        return len(self.find_agent_processes()) > 0

    # -------- CLOSE SETTINGS WINDOW (NEW) --------
    def close_settings_window(self):
        for p in psutil.process_iter(["name"]):
            try:
                if p.info["name"] and p.info["name"].lower() == "systemsettings.exe":
                    p.terminate()
            except:
                pass

    # -------- FORCE FULLSCREEN FOREGROUND (UPDATED) --------
    def bring_agent_fullscreen(self):
        agent_pids = [p.pid for p in self.find_agent_processes()]
        if not agent_pids:
            return False

        def enum_handler(hwnd, hwnds):
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                if pid in agent_pids and win32gui.IsWindowVisible(hwnd):
                    hwnds.append(hwnd)
            except:
                pass

        hwnds = []
        win32gui.EnumWindows(enum_handler, hwnds)

        for hwnd in hwnds:
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
                win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
                return True
            except:
                pass

        return False

    # -------- TELEGRAM --------
    def send_telegram_message_with_screenshot(self, message, screenshot_path):
        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendPhoto"
            with open(screenshot_path, "rb") as img:
                data = {"chat_id": TELEGRAM_CHAT_ID, "caption": message}
                files = {"photo": img}
                requests.post(url, data=data, files=files, timeout=10)
        except Exception as e:
            print("Telegram error:", e)

    # -------- CLOSE + REOPEN LOGIC --------
    def close_app(self):
        try:
            if not self.is_app_running():
                return False

            subprocess.run(["taskkill", "/IM", AGENT_EXE_NAME, "/F"], check=False)
            time.sleep(2)

            reopened = False
            if os.path.exists(AGENT_APP_PATH):
                subprocess.Popen(AGENT_APP_PATH)
                time.sleep(8)
                reopened = self.is_app_running()

            if reopened:
                self.close_settings_window()
                time.sleep(1)

                self.bring_agent_fullscreen()
                time.sleep(1)

                screenshot_path = os.path.join(
                    os.path.expanduser("~"), "Desktop", "agent_screenshot.png"
                )
                ImageGrab.grab().save(screenshot_path)

                msg = (
                    f"#Agent_restarted\n"
                    f"#{self.pc_name}\n"
                    f"Time: {now_str()}\n"
                    f"Reason: Inactivity ({INACTIVITY_TIMEOUT}s)"
                )

                self.send_telegram_message_with_screenshot(msg, screenshot_path)

                # 🔥 DELETE SCREENSHOT AFTER SEND
                try:
                    os.remove(screenshot_path)
                except:
                    pass

                # 🔥 FINAL CLOSE
                subprocess.run(["taskkill", "/IM", AGENT_EXE_NAME, "/F"], check=False)

            return reopened

        except Exception as e:
            print("close_app error:", e)
            return False

    # -------- MONITOR LOOP --------
    def monitor_inactivity(self):
        while self.monitoring:
            inactivity = time.time() - self.last_activity_time

            if not self.is_app_running():
                time.sleep(10)
                continue

            if inactivity > INACTIVITY_TIMEOUT:
                self.close_app()

            time.sleep(10)

    def run(self):
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            self.monitoring = False


if __name__ == "__main__":
    try:
        import ctypes, sys
        if sys.platform == "win32":
            hwnd = ctypes.windll.kernel32.GetConsoleWindow()
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except:
        pass

    AgentActivityMonitor().run()
