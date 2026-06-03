# all imports
import os
import json
import csv
import configparser
import threading
import time
import shutil
import dateparser  # NEW: For NLP dates
from datetime import datetime
from functools import wraps
from plyer import notification
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.prompt import Prompt
from rich.markdown import Markdown

# configuration parser
config = configparser.RawConfigParser()

# configuration file
CONFIG_FILE = "settings.ini"

# function to initiate the configurations
def init_config():
    # we look for the settings file and if not exisiting its created
    if not os.path.exists(CONFIG_FILE):
        config['SETTINGS'] = {
            'DB_FILE': 'tasks_db.json', 
            'DATE_FORMAT': '%d-%m-%Y', 
            'THEME': 'cyan'
        }
        with open(CONFIG_FILE, 'w') as f: config.write(f)
    config.read(CONFIG_FILE)

# the function is initialized to run
init_config()

# function to validate inputs
def validate_input(func):
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        try:
            return func(self, *args, **kwargs)
        except Exception as e:
            self.message = f"[bold red] Error: {e}[/bold red]"
    return wrapper

# tasks manager class
class TaskManager:

    # a function to initialize all the variables of the program
    def __init__(self):
        self.console = Console()
        self.db_path = config.get('SETTINGS', 'DB_FILE', fallback='tasks_db.json')
        self.bak_path = self.db_path + ".bak"
        self.date_fmt = config.get('SETTINGS', 'DATE_FORMAT', fallback='%d-%m-%Y')
        self.theme = config.get('SETTINGS', 'THEME', fallback='cyan')
        self.tasks = self._load_data()
        self.is_running = True
        self.message = ""
        
        threading.Thread(target=self._notification_engine, daemon=True).start()

    # function to load the data with corruption recovery
    def _load_data(self):
        for path in [self.db_path, self.bak_path]:
            if os.path.exists(path):
                try:
                    with open(path, "r") as f: return json.load(f)
                except: continue
        return []

    # function to save tasks based on their priority
    def _save_data(self):
        prio_order = {"High": 0, "Medium": 1, "Low": 2}
        self.tasks.sort(key=lambda x: (
            prio_order.get(x.get('priority', 'Medium'), 1),
            x.get('date', '99-99-9999'),
            x.get('time', '00:00')
        ))

        # opens the db_path to write the Activities
        with open(self.db_path, "w") as f:
            json.dump(self.tasks, f, indent=4)
        shutil.copy2(self.db_path, self.bak_path)

    # function to send notifications for any available tasks
    def _notification_engine(self):
        while self.is_running:
            now = datetime.now()
            curr_time, curr_date = now.strftime("%H:%M"), now.strftime(self.date_fmt)
            for task in self.tasks:
                if not task.get("done") and task.get("time") == curr_time and task.get("date") == curr_date:
                    notification.notify(title="Task Due Now!", message=f"{task.get('name')}\nThis is now dew.", timeout=10)
            time.sleep(60)

    # function validate the input
    @validate_input
    def add_activity(self):
        name = Prompt.ask("Task Name")
        prio = Prompt.ask("Priority", choices=["High", "Medium", "Low"], default="Medium")
        
        # NLP DATE PARSING
        raw_date = Prompt.ask("When? (e.g., 'Tomorrow at 3pm' or 'Friday')", default="today")
        parsed_dt = dateparser.parse(raw_date, settings={'PREFER_DATES_FROM': 'future'})
        
        if not parsed_dt:
            raise ValueError("Could not understand that date/time.")

        tm = parsed_dt.strftime("%H:%M")
        dt = parsed_dt.strftime(self.date_fmt)
        dy = parsed_dt.strftime("%A")

        self.tasks.append({
            "name": name, "priority": prio, "time": tm, 
            "date": dt, "day": dy, "done": False
        })
        self._save_data()
        self.message = f"[bold green]✔ Added for {dy}, {dt} at {tm}[/bold green]"

    # function for the commandline interface for the program
    def generate_ui(self, show_archive=False):
        total = len(self.tasks)
        done_tasks = [t for t in self.tasks if t.get("done")]
        active_tasks = [t for t in self.tasks if not t.get("done")]
        percent = (len(done_tasks) / total * 100) if total > 0 else 0
        clock = datetime.now().strftime("%H:%M:%S | %A, %b %d")
        
        grid = Table.grid(expand=True)
        grid.add_column(justify="left")
        grid.add_column(justify="right")
        grid.add_row(f"[bold {self.theme}] {clock}[/]", f"[bold white]Done: {percent:.0f}%[/]")
        
        main_layout = Table.grid(expand=True)
        if self.message:
            main_layout.add_row(Panel(self.message, border_style="green" if "✔" in self.message else "red"))
        else:
            main_layout.add_row(Panel(grid, style="dim", border_style=self.theme))

        title = "ARCHIVE" if show_archive else "ACTIVE TASKS"
        table = Table(box=None, expand=True, header_style=f"bold {self.theme}", title=title)
        table.add_column("ID", justify="center", width=4)
        table.add_column("Priority", justify="center")
        table.add_column("Activity", ratio=2)
        table.add_column("Scheduled", justify="center")
        
        for i, task in enumerate(self.tasks):
            if task.get("done", False) == show_archive:
                prio = task.get('priority', 'Medium')
                style = {"High": "bold red", "Medium": "yellow", "Low": "green"}.get(prio, "white")
                # Show short day + time
                sched = f"{task.get('day', '')[:3]} {task.get('time', '')}"
                table.add_row(str(i+1), prio, Markdown(task.get("name", "")), sched, style=style)
        
        main_layout.add_row(table)
        return main_layout

    # function to view any archived tasks
    def view_archive(self):
        while True:
            os.system("cls" if os.name == "nt" else "clear")
            self.console.print(self.generate_ui(show_archive=True))
            self.console.print(f"\n[bold {self.theme}]1[/] Delete | [bold {self.theme}]2[/] Purge | [bold {self.theme}]3[/] Back")
            choice = Prompt.ask("Action", choices=["1", "2", "3"], show_choices=False)
            if choice == "1":
                idx = int(Prompt.ask("ID to delete")) - 1
                if 0 <= idx < len(self.tasks): del self.tasks[idx]; self._save_data()
            elif choice == "2":
                self.tasks = [t for t in self.tasks if not t.get("done")]; self._save_data()
            else: break

    # function to run the whole program
    def run(self):
        while True:
            os.system("cls" if os.name == "nt" else "clear")
            self.console.print(self.generate_ui())
            self.console.print(f"\n[bold {self.theme}]1[/] Add | [bold {self.theme}]2[/] Done | [bold {self.theme}]3[/] Archive | [bold {self.theme}]4[/] Exit")
            choice = Prompt.ask("Action", choices=["1", "2", "3", "4"], show_choices=False)

            if choice == "1": self.add_activity()
            elif choice == "2":
                idx = int(Prompt.ask("Task ID")) - 1
                if 0 <= idx < len(self.tasks): 
                    self.tasks[idx]["done"] = True
                    self._save_data()
                    self.message = "[bold green]✔ Task archived![/bold green]"
            elif choice == "3": self.view_archive()
            elif choice == "4": self.is_running = False; break
            
            if self.message:
                os.system("cls" if os.name == "nt" else "clear")
                self.console.print(self.generate_ui())
                time.sleep(1.5); self.message = ""

if __name__ == "__main__":
    TaskManager().run()
