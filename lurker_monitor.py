import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import socket
import threading
import time
import datetime
import csv
import urllib.request
import json

class TwitchLurkerMonitor:
    def __init__(self, root):
        self.root = root
        self.root.title("Twitch Lurker Monitor")
        self.root.geometry("950x600")
        self.root.configure(bg="#18181b")

        self.running = False
        self.channel = ""
        self.sock = None
        self.users = {}
        self.lock = threading.Lock()

        self.setup_styles()
        self.build_ui()
        self.update_ui_loop()

    def setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview",
                        background="#1f1f23",
                        foreground="#efeff1",
                        fieldbackground="#1f1f23",
                        rowheight=28,
                        borderwidth=0,
                        font=("Segoe UI", 10))
        style.configure("Treeview.Heading",
                        background="#26262c",
                        foreground="#adadb8",
                        font=("Segoe UI", 10, "bold"),
                        borderwidth=0)
        style.map("Treeview", background=[("selected", "#9147ff")])

    def build_ui(self):
        top_frame = tk.Frame(self.root, bg="#18181b", pady=12, padx=15)
        top_frame.pack(fill="x")

        tk.Label(top_frame, text="Channel:", bg="#18181b", fg="#efeff1", font=("Segoe UI", 10, "bold")).pack(side="left")
        
        self.channel_entry = tk.Entry(top_frame, bg="#26262c", fg="#efeff1", insertbackground="white",
                                      font=("Segoe UI", 11), relief="flat", width=20)
        self.channel_entry.pack(side="left", padx=(8, 12), ipady=4)
        self.channel_entry.bind("<Return>", lambda e: self.toggle_monitoring())

        self.start_btn = tk.Button(top_frame, text="Start Monitoring", bg="#9147ff", fg="white",
                                   font=("Segoe UI", 10, "bold"), relief="flat", padx=14, pady=4,
                                   command=self.toggle_monitoring, cursor="hand2")
        self.start_btn.pack(side="left", padx=(0, 10))

        self.export_btn = tk.Button(top_frame, text="Export CSV", bg="#26262c", fg="#efeff1",
                                    font=("Segoe UI", 10), relief="flat", padx=12, pady=4,
                                    command=self.export_csv, cursor="hand2")
        self.export_btn.pack(side="left")

        tk.Label(top_frame, text="Filter:", bg="#18181b", fg="#adadb8", font=("Segoe UI", 10)).pack(side="right", padx=(10, 5))
        self.search_var = tk.StringVar()
        self.search_entry = tk.Entry(top_frame, textvariable=self.search_var, bg="#26262c", fg="#efeff1",
                                     insertbackground="white", font=("Segoe UI", 10), relief="flat", width=18)
        self.search_entry.pack(side="right", ipady=3)

        stats_frame = tk.Frame(self.root, bg="#0e0e10", pady=8, padx=15)
        stats_frame.pack(fill="x")

        self.status_label = tk.Label(stats_frame, text="Status: Idle", bg="#0e0e10", fg="#adadb8", font=("Segoe UI", 9, "bold"))
        self.status_label.pack(side="left")

        self.counts_label = tk.Label(stats_frame, text="Active: 0  |  Lurkers: 0  |  Chatters: 0  |  Total Tracked: 0",
                                     bg="#0e0e10", fg="#efeff1", font=("Segoe UI", 9))
        self.counts_label.pack(side="right")

        table_frame = tk.Frame(self.root, bg="#18181b", padx=15, pady=10)
        table_frame.pack(fill="both", expand=True)

        columns = ("username", "status", "joined", "left", "duration", "messages", "role")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings")

        headers = {
            "username": ("Username", 160),
            "status": ("Status", 90),
            "joined": ("First Joined", 110),
            "left": ("Last Left", 110),
            "duration": ("Time in Chat", 120),
            "messages": ("Messages", 90),
            "role": ("Type", 100)
        }

        for col, (text, width) in headers.items():
            self.tree.heading(col, text=text, command=lambda c=col: self.sort_column(c, False))
            self.tree.column(col, width=width, anchor="center" if col != "username" else "w")

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
    def toggle_monitoring(self):
        if not self.running:
            ch = self.channel_entry.get().strip().lower().lstrip("#")
            if not ch:
                messagebox.showwarning("Missing Channel", "Please enter a Twitch channel name.")
                return
            self.channel = ch
            self.users.clear()
            self.running = True
            self.start_btn.config(text="Stop Monitoring", bg="#eb0400")
            self.channel_entry.config(state="disabled")
            self.status_label.config(text=f"Status: Connected to #{self.channel}", fg="#00f593")

            threading.Thread(target=self.irc_worker, daemon=True).start()
            threading.Thread(target=self.api_poller, daemon=True).start()
        else:
            self.running = False
            if self.sock:
                try:
                    self.sock.close()
                except Exception:
                    pass
            now = time.time()
            now_str = datetime.datetime.now().strftime("%H:%M:%S")
            with self.lock:
                for u in self.users.values():
                    if u["present"]:
                        u["accumulated"] += now - u["last_join_ts"]
                        u["present"] = False
                        u["last_left"] = now_str
            self.start_btn.config(text="Start Monitoring", bg="#9147ff")
            self.channel_entry.config(state="normal")
            self.status_label.config(text="Status: Stopped", fg="#adadb8")

    def record_join(self, username):
        if not username or username.startswith("justinfan"):
            return
        now = time.time()
        now_str = datetime.datetime.now().strftime("%H:%M:%S")
        with self.lock:
            if username not in self.users:
                self.users[username] = {
                    "username": username,
                    "present": True,
                    "first_joined": now_str,
                    "last_left": "-",
                    "last_join_ts": now,
                    "accumulated": 0.0,
                    "messages": 0
                }
            elif not self.users[username]["present"]:
                self.users[username]["present"] = True
                self.users[username]["last_join_ts"] = now
                self.users[username]["last_left"] = "-"

    def record_part(self, username):
        if not username:
            return
        now = time.time()
        now_str = datetime.datetime.now().strftime("%H:%M:%S")
        with self.lock:
            if username in self.users and self.users[username]["present"]:
                self.users[username]["accumulated"] += now - self.users[username]["last_join_ts"]
                self.users[username]["present"] = False
                self.users[username]["last_left"] = now_str

    def record_message(self, username):
        self.record_join(username)
        with self.lock:
            if username in self.users:
                self.users[username]["messages"] += 1

    def irc_worker(self):
        while self.running:
            try:
                self.sock = socket.socket()
                self.sock.settimeout(15)
                self.sock.connect(("irc.chat.twitch.tv", 6667))
                self.sock.send(b"CAP REQ :twitch.tv/membership\r\n")
                self.sock.send(b"PASS SCHMOOPIIE\r\n")
                self.sock.send(f"NICK justinfan{int(time.time()) % 90000 + 10000}\r\n".encode())
                self.sock.send(f"JOIN #{self.channel}\r\n".encode())

                buffer = ""
                while self.running:
                    try:
                        data = self.sock.recv(4096).decode("utf-8", errors="ignore")
                        if not data:
                            break
                        buffer += data
                        while "\r\n" in buffer:
                            line, buffer = buffer.split("\r\n", 1)
                            self.parse_irc_line(line)
                    except socket.timeout:
                        continue
            except Exception:
                if self.running:
                    time.sleep(3)

    def parse_irc_line(self, line):
        if line.startswith("PING"):
            self.sock.send(b"PONG :tmi.twitch.tv\r\n")
            return

        parts = line.split(" ")
        if len(parts) < 3:
            return

        prefix = parts[0]
        command = parts[1]

        if "!" in prefix:
            username = prefix[1:].split("!")[0].lower()
            if command == "JOIN":
                self.record_join(username)
            elif command == "PART":
                self.record_part(username)
            elif command == "PRIVMSG":
                self.record_message(username)
        elif command == "353":
            if ":" in line:
                names = line.split(":", 2)[-1].strip().split(" ")
                for name in names:
                    self.record_join(name.lower())
    def api_poller(self):
        url = f"https://twitch.tv{self.channel}/chatters"
        while self.running:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    chatters = data.get("chatters", {})
                    current_set = set()
                    for group in chatters.values():
                        for user in group:
                            current_set.add(user.lower())

                    if current_set:
                        for user in current_set:
                            self.record_join(user)
                        with self.lock:
                            tracked = list(self.users.keys())
                        for user in tracked:
                            if user not in current_set:
                                self.record_part(user)
            except Exception:
                pass

            for _ in range(30):
                if not self.running:
                    break
                time.sleep(1)

    @staticmethod
    def format_duration(seconds):
        seconds = int(seconds)
        h, rem = divmod(seconds, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def update_ui_loop(self):
        query = self.search_var.get().strip().lower()
        now = time.time()

        with self.lock:
            snapshot = []
            active_count = 0
            lurker_count = 0
            chatter_count = 0

            for u in self.users.values():
                total_sec = u["accumulated"] + (now - u["last_join_ts"] if u["present"] else 0)
                is_lurker = u["messages"] == 0
                if u["present"]:
                    active_count += 1
                    if is_lurker:
                        lurker_count += 1
                    else:
                        chatter_count += 1

                if query and query not in u["username"]:
                    continue

                snapshot.append((
                    u["username"],
                    "In Chat" if u["present"] else "Left",
                    u["first_joined"],
                    u["last_left"],
                    self.format_duration(total_sec),
                    u["messages"],
                    "Lurker" if is_lurker else "Chatter",
                    total_sec
                ))

        snapshot.sort(key=lambda x: (x[1] == "In Chat", x[7]), reverse=True)

        selected = self.tree.selection()
        selected_user = self.tree.item(selected[0])["values"][0] if selected else None

        self.tree.delete(*self.tree.get_children())
        for row in snapshot:
            item_id = self.tree.insert("", "end", values=row[:7])
            if selected_user and row[0] == selected_user:
                self.tree.selection_set(item_id)

        self.counts_label.config(
            text=f"Active: {active_count}  |  Lurkers: {lurker_count}  |  Chatters: {chatter_count}  |  Total Tracked: {len(self.users)}"
        )

        self.root.after(1000, self.update_ui_loop)

    def sort_column(self, col, reverse):
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        if col == "messages":
            items.sort(key=lambda t: int(t[0]), reverse=reverse)
        else:
            items.sort(reverse=reverse)
        for index, (_, k) in enumerate(items):
            self.tree.move(k, "", index)
        self.tree.heading(col, command=lambda: self.sort_column(col, not reverse))

    def export_csv(self):
        if not self.users:
            messagebox.showinfo("No Data", "No session data to export yet.")
            return
        file_path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile=f"{self.channel}_lurkers_{datetime.date.today()}.csv"
        )
        if not file_path:
            return

        now = time.time()
        with self.lock, open(file_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Username", "Status", "First Joined", "Last Left", "Time in Chat", "Messages", "Type"])
            for u in self.users.values():
                total_sec = u["accumulated"] + (now - u["last_join_ts"] if u["present"] else 0)
                writer.writerow([
                    u["username"],
                    "In Chat" if u["present"] else "Left",
                    u["first_joined"],
                    u["last_left"],
                    self.format_duration(total_sec),
                    u["messages"],
                    "Lurker" if u["messages"] == 0 else "Chatter"
                ])
        messagebox.showinfo("Exported", "Session data saved successfully!")

if __name__ == "__main__":
    root = tk.Tk()
    app = TwitchLurkerMonitor(root)
    root.mainloop()
