import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import socket
import threading
import time
import datetime
import csv
import json
import os
import sys
import winsound
import requests
import certifi

CONFIG_FILE = "twitch_config.json"
IDLE_TIMEOUT_SEC = 600  # 10 minutes without chatting -> Idle
DEFAULT_IGNORED_BOTS = [
    "streamelements", "nightbot", "moobot", "streamlabs",
    "fossabot", "wizebot", "tangiabot", "streamstickers", "commanderroot"
]

class TwitchLurkerMonitor:
    def __init__(self, root):
        self.root = root
        self.root.title("Twitch Lurker Monitor Pro")
        self.root.geometry("1260x660")
        self.root.configure(bg="#18181b")

        try:
            base_path = getattr(sys, "_MEIPASS", os.path.abspath("."))
            self.root.iconbitmap(os.path.join(base_path, "app_icon.ico"))
        except Exception:
            pass

        self.running = False
        self.channel = ""
        self.broadcaster_id = ""
        self.sock = None
        self.users = {}
        self.vips = set()
        self.mods = set()
        self.followers = set()
        self.followers_loaded = False
        self.alerted_users = set()
        self.alerted_non_followers = set()
        self.lock = threading.Lock()

        self.config = self.load_config()
        self.ignored_bots = {b.strip().lower() for b in self.config.get("ignored_bots", DEFAULT_IGNORED_BOTS) if b.strip()}
        self.custom_wav = self.config.get("custom_wav", "")
        self.non_fol_wav = self.config.get("non_fol_wav", "")
        self.discord_webhook = self.config.get("discord_webhook", "")
        self.discord_enabled = self.config.get("discord_enabled", True)

        self.setup_styles()
        self.build_ui()
        self.update_ui_loop()

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            "channel": "",
            "client_id": "",
            "oauth_token": "",
            "sound_alerts": True,
            "popup_alerts": True,
            "non_fol_alerts": True,
            "custom_wav": "",
            "non_fol_wav": "",
            "discord_webhook": "",
            "discord_enabled": True,
            "ignored_bots": DEFAULT_IGNORED_BOTS
        }

    def save_config(self):
        data = {
            "channel": self.channel_entry.get().strip().lower().lstrip("#"),
            "client_id": self.client_id_entry.get().strip(),
            "oauth_token": self.token_entry.get().strip().replace("oauth:", ""),
            "sound_alerts": self.sound_var.get(),
            "popup_alerts": self.popup_var.get(),
            "non_fol_alerts": self.non_fol_var.get(),
            "custom_wav": self.custom_wav,
            "non_fol_wav": self.non_fol_wav,
            "discord_webhook": self.discord_webhook,
            "discord_enabled": self.discord_enabled,
            "ignored_bots": sorted(self.ignored_bots)
        }
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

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
        top_frame = tk.Frame(self.root, bg="#18181b", pady=10, padx=15)
        top_frame.pack(fill="x")

        tk.Label(top_frame, text="Channel:", bg="#18181b", fg="#efeff1", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.channel_entry = tk.Entry(top_frame, bg="#26262c", fg="#efeff1", insertbackground="white",
                                      font=("Segoe UI", 10), relief="flat", width=14)
        self.channel_entry.insert(0, self.config.get("channel", ""))
        self.channel_entry.pack(side="left", padx=(6, 8), ipady=4)
        self.channel_entry.bind("<Return>", lambda e: self.toggle_monitoring())

        self.start_btn = tk.Button(top_frame, text="Start Monitoring", bg="#9147ff", fg="white",
                                   font=("Segoe UI", 10, "bold"), relief="flat", padx=11, pady=4,
                                   command=self.toggle_monitoring, cursor="hand2")
        self.start_btn.pack(side="left", padx=(0, 5))

        self.test_btn = tk.Button(top_frame, text="Test Auth", bg="#26262c", fg="#efeff1",
                                  font=("Segoe UI", 9), relief="flat", padx=8, pady=4,
                                  command=self.test_auth, cursor="hand2")
        self.test_btn.pack(side="left", padx=(0, 5))

        self.bots_btn = tk.Button(top_frame, text="Ignore Bots", bg="#26262c", fg="#efeff1",
                                  font=("Segoe UI", 9), relief="flat", padx=8, pady=4,
                                  command=self.open_bot_blocker, cursor="hand2")
        self.bots_btn.pack(side="left", padx=(0, 5))

        self.sound_cfg_btn = tk.Button(top_frame, text="Alert Sound", bg="#26262c", fg="#efeff1",
                                       font=("Segoe UI", 9), relief="flat", padx=8, pady=4,
                                       command=self.open_sound_settings, cursor="hand2")
        self.sound_cfg_btn.pack(side="left", padx=(0, 5))

        self.discord_btn = tk.Button(top_frame, text="Discord Hook", bg="#5865F2", fg="white",
                                     font=("Segoe UI", 9, "bold"), relief="flat", padx=8, pady=4,
                                     command=self.open_discord_settings, cursor="hand2")
        self.discord_btn.pack(side="left", padx=(0, 5))

        self.test_alert_btn = tk.Button(top_frame, text="Test Alert", bg="#26262c", fg="#00f593",
                                        font=("Segoe UI", 9, "bold"), relief="flat", padx=8, pady=4,
                                        command=self.test_vip_mod_alert, cursor="hand2")
        self.test_alert_btn.pack(side="left", padx=(0, 5))

        self.export_btn = tk.Button(top_frame, text="Export CSV", bg="#26262c", fg="#efeff1",
                                    font=("Segoe UI", 9), relief="flat", padx=8, pady=4,
                                    command=self.export_csv, cursor="hand2")
        self.export_btn.pack(side="left", padx=(0, 6))

        self.sound_var = tk.BooleanVar(value=self.config.get("sound_alerts", True))
        self.popup_var = tk.BooleanVar(value=self.config.get("popup_alerts", True))
        self.non_fol_var = tk.BooleanVar(value=self.config.get("non_fol_alerts", True))

        tk.Checkbutton(top_frame, text="Sound", variable=self.sound_var, bg="#18181b", fg="#efeff1",
                       selectcolor="#26262c", activebackground="#18181b", activeforeground="#efeff1").pack(side="left", padx=2)
        tk.Checkbutton(top_frame, text="Popup", variable=self.popup_var, bg="#18181b", fg="#efeff1",
                       selectcolor="#26262c", activebackground="#18181b", activeforeground="#efeff1").pack(side="left", padx=2)
        tk.Checkbutton(top_frame, text="Non-Fol Alert", variable=self.non_fol_var, bg="#18181b", fg="#ffb3ba",
                       selectcolor="#26262c", activebackground="#18181b", activeforeground="#ffb3ba").pack(side="left", padx=2)
        auth_frame = tk.Frame(self.root, bg="#18181b", pady=6, padx=15)
        auth_frame.pack(fill="x")

        tk.Label(auth_frame, text="Client ID:", bg="#18181b", fg="#adadb8", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.client_id_entry = tk.Entry(auth_frame, bg="#26262c", fg="#efeff1", insertbackground="white",
                                        font=("Segoe UI", 9), relief="flat", width=26)
        self.client_id_entry.insert(0, self.config.get("client_id", ""))
        self.client_id_entry.pack(side="left", padx=(6, 14), ipady=3)

        tk.Label(auth_frame, text="OAuth Token:", bg="#18181b", fg="#adadb8", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.token_entry = tk.Entry(auth_frame, bg="#26262c", fg="#efeff1", insertbackground="white",
                                    font=("Segoe UI", 9), relief="flat", width=28, show="*")
        self.token_entry.insert(0, self.config.get("oauth_token", ""))
        self.token_entry.pack(side="left", padx=(6, 12), ipady=3)

        tk.Label(auth_frame, text="Filter:", bg="#18181b", fg="#adadb8", font=("Segoe UI", 9)).pack(side="right", padx=(8, 4))
        self.search_var = tk.StringVar()
        self.search_entry = tk.Entry(auth_frame, textvariable=self.search_var, bg="#26262c", fg="#efeff1",
                                     insertbackground="white", font=("Segoe UI", 9), relief="flat", width=16)
        self.search_entry.pack(side="right", ipady=3)

        stats_frame = tk.Frame(self.root, bg="#0e0e10", pady=8, padx=15)
        stats_frame.pack(fill="x", pady=(6, 0))

        self.status_label = tk.Label(stats_frame, text="Status: Idle", bg="#0e0e10", fg="#adadb8", font=("Segoe UI", 9, "bold"))
        self.status_label.pack(side="left")

        self.counts_label = tk.Label(stats_frame, text="Active: 0  |  Lurkers: 0  |  Chatters: 0  |  Idle: 0  |  Non-Followers: 0  |  Total: 0",
                                     bg="#0e0e10", fg="#efeff1", font=("Segoe UI", 9))
        self.counts_label.pack(side="right")

        table_frame = tk.Frame(self.root, bg="#18181b", padx=15, pady=10)
        table_frame.pack(fill="both", expand=True)

        columns = ("username", "badge", "following", "status", "joined", "left", "duration", "messages", "role")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings")

        self.tree.tag_configure("non_follower", background="#3b1d24", foreground="#ffb3ba")

        headers = {
            "username": ("Username", 155),
            "badge": ("Badge", 85),
            "following": ("Following", 85),
            "status": ("Status", 90),
            "joined": ("First Joined", 110),
            "left": ("Last Left", 110),
            "duration": ("Time in Chat", 110),
            "messages": ("Messages", 80),
            "role": ("Activity", 90)
        }

        for col, (text, width) in headers.items():
            self.tree.heading(col, text=text, command=lambda c=col: self.sort_column(c, False))
            self.tree.column(col, width=width, anchor="center" if col != "username" else "w")

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def open_discord_settings(self):
        win = tk.Toplevel(self.root)
        win.title("Discord Non-Follower Webhook")
        win.geometry("490x230")
        win.configure(bg="#18181b")
        win.transient(self.root)
        win.grab_set()

        try:
            base_path = getattr(sys, "_MEIPASS", os.path.abspath("."))
            win.iconbitmap(os.path.join(base_path, "app_icon.ico"))
        except Exception:
            pass

        tk.Label(win, text="Discord Webhook URL (Alerts when Non-Followers Join)", bg="#18181b", fg="#efeff1",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=20, pady=(14, 6))

        url_entry = tk.Entry(win, bg="#26262c", fg="#efeff1", insertbackground="white",
                             font=("Segoe UI", 9), relief="flat")
        url_entry.insert(0, self.discord_webhook)
        url_entry.pack(fill="x", padx=20, ipady=5)

        enabled_var = tk.BooleanVar(value=self.discord_enabled)
        tk.Checkbutton(win, text="Enable Discord Webhook Alerts for Non-Followers", variable=enabled_var,
                       bg="#18181b", fg="#00f593", selectcolor="#26262c",
                       activebackground="#18181b", activeforeground="#00f593",
                       font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=20, pady=(10, 6))

        def save_hook():
            self.discord_webhook = url_entry.get().strip()
            self.discord_enabled = enabled_var.get()
            self.save_config()
            win.destroy()

        def test_hook():
            hook = url_entry.get().strip()
            if not hook.startswith("http"):
                messagebox.showwarning("Invalid URL", "Please paste a valid Discord Webhook URL first.", parent=win)
                return
            self.discord_webhook = hook
            self.discord_enabled = enabled_var.get()
            self.save_config()
            ch_display = self.channel or self.channel_entry.get().strip().lower().lstrip("#") or "your_channel"
            self.send_discord_non_follower("test_non_follower", ch_display, is_test=True)
            messagebox.showinfo("Sent!", "Test alert sent to your Discord channel!", parent=win)

        btn_row = tk.Frame(win, bg="#18181b", pady=10)
        btn_row.pack()

        tk.Button(btn_row, text="Save & Close", bg="#5865F2", fg="white", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=14, pady=5, command=save_hook, cursor="hand2").pack(side="left", padx=6)
        tk.Button(btn_row, text="Test Webhook", bg="#26262c", fg="#00f593", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=12, pady=5, command=test_hook, cursor="hand2").pack(side="left", padx=6)
        tk.Button(btn_row, text="Cancel", bg="#26262c", fg="#efeff1", font=("Segoe UI", 9),
                  relief="flat", padx=12, pady=5, command=win.destroy, cursor="hand2").pack(side="left", padx=6)
    def open_sound_settings(self):
        win = tk.Toplevel(self.root)
        win.title("Custom Alert Sounds (.wav)")
        win.geometry("470x340")
        win.configure(bg="#18181b")
        win.transient(self.root)
        win.grab_set()

        try:
            base_path = getattr(sys, "_MEIPASS", os.path.abspath("."))
            win.iconbitmap(os.path.join(base_path, "app_icon.ico"))
        except Exception:
            pass

        tk.Label(win, text="1. VIP / Mod Join Alert Sound (.wav)", bg="#18181b", fg="#00f593",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=20, pady=(14, 4))

        vip_name = os.path.basename(self.custom_wav) if (self.custom_wav and os.path.exists(self.custom_wav)) else "Default Two-Tone Chime"
        vip_label = tk.Label(win, text=f"Current: {vip_name}", bg="#26262c", fg="#efeff1",
                             font=("Segoe UI", 9), padx=10, pady=5, anchor="w")
        vip_label.pack(fill="x", padx=20, pady=2)

        def choose_vip_wav():
            fp = filedialog.askopenfilename(title="Select VIP/Mod Alert Sound (.wav)", filetypes=[("WAV Audio Files", "*.wav")])
            if fp:
                self.custom_wav = fp
                self.save_config()
                vip_label.config(text=f"Current: {os.path.basename(fp)}")
                self.play_alert_sound()

        def reset_vip_wav():
            self.custom_wav = ""
            self.save_config()
            vip_label.config(text="Current: Default Two-Tone Chime")
            self.play_alert_sound()

        vip_row = tk.Frame(win, bg="#18181b", pady=4)
        vip_row.pack(anchor="w", padx=20)
        tk.Button(vip_row, text="Browse .WAV...", bg="#9147ff", fg="white", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=10, pady=4, command=choose_vip_wav, cursor="hand2").pack(side="left", padx=(0, 6))
        tk.Button(vip_row, text="Default Chime", bg="#26262c", fg="#efeff1", font=("Segoe UI", 9),
                  relief="flat", padx=10, pady=4, command=reset_vip_wav, cursor="hand2").pack(side="left", padx=(0, 6))
        tk.Button(vip_row, text="Test", bg="#26262c", fg="#00f593", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=10, pady=4, command=self.play_alert_sound, cursor="hand2").pack(side="left")

        tk.Label(win, text="2. Non-Follower Join Alert Sound (.wav)", bg="#18181b", fg="#ffb3ba",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=20, pady=(16, 4))

        nf_name = os.path.basename(self.non_fol_wav) if (self.non_fol_wav and os.path.exists(self.non_fol_wav)) else "Default Low Warning Beep"
        nf_label = tk.Label(win, text=f"Current: {nf_name}", bg="#26262c", fg="#efeff1",
                            font=("Segoe UI", 9), padx=10, pady=5, anchor="w")
        nf_label.pack(fill="x", padx=20, pady=2)

        def choose_nf_wav():
            fp = filedialog.askopenfilename(title="Select Non-Follower Alert Sound (.wav)", filetypes=[("WAV Audio Files", "*.wav")])
            if fp:
                self.non_fol_wav = fp
                self.save_config()
                nf_label.config(text=f"Current: {os.path.basename(fp)}")
                self.play_non_follower_sound()

        def reset_nf_wav():
            self.non_fol_wav = ""
            self.save_config()
            nf_label.config(text="Current: Default Low Warning Beep")
            self.play_non_follower_sound()

        nf_row = tk.Frame(win, bg="#18181b", pady=4)
        nf_row.pack(anchor="w", padx=20)
        tk.Button(nf_row, text="Browse .WAV...", bg="#9147ff", fg="white", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=10, pady=4, command=choose_nf_wav, cursor="hand2").pack(side="left", padx=(0, 6))
        tk.Button(nf_row, text="Default Beep", bg="#26262c", fg="#efeff1", font=("Segoe UI", 9),
                  relief="flat", padx=10, pady=4, command=reset_nf_wav, cursor="hand2").pack(side="left", padx=(0, 6))
        tk.Button(nf_row, text="Test", bg="#26262c", fg="#ffb3ba", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=10, pady=4, command=self.play_non_follower_sound, cursor="hand2").pack(side="left")

        tk.Button(win, text="Done", bg="#26262c", fg="#efeff1", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=18, pady=5, command=win.destroy, cursor="hand2").pack(pady=(18, 10))

    def open_bot_blocker(self):
        win = tk.Toplevel(self.root)
        win.title("Ignored Bots / Block List")
        win.geometry("360x420")
        win.configure(bg="#18181b")
        win.transient(self.root)
        win.grab_set()

        try:
            base_path = getattr(sys, "_MEIPASS", os.path.abspath("."))
            win.iconbitmap(os.path.join(base_path, "app_icon.ico"))
        except Exception:
            pass

        tk.Label(win, text="Blocked Usernames (Hidden from Tracking)", bg="#18181b", fg="#efeff1",
                 font=("Segoe UI", 10, "bold")).pack(pady=(12, 6))

        entry_frame = tk.Frame(win, bg="#18181b", padx=15)
        entry_frame.pack(fill="x", pady=4)

        bot_entry = tk.Entry(entry_frame, bg="#26262c", fg="#efeff1", insertbackground="white",
                             font=("Segoe UI", 10), relief="flat")
        bot_entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 8))

        list_frame = tk.Frame(win, bg="#18181b", padx=15, pady=8)
        list_frame.pack(fill="both", expand=True)

        listbox = tk.Listbox(list_frame, bg="#1f1f23", fg="#efeff1", selectbackground="#9147ff",
                             font=("Segoe UI", 10), relief="flat", borderwidth=0)
        listbox.pack(side="left", fill="both", expand=True)

        sb = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
        listbox.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")

        def refresh_listbox():
            listbox.delete(0, tk.END)
            for b in sorted(self.ignored_bots):
                listbox.insert(tk.END, b)

        def add_bot(event=None):
            name = bot_entry.get().strip().lower().lstrip("@")
            if not name:
                return
            self.ignored_bots.add(name)
            with self.lock:
                self.users.pop(name, None)
            self.save_config()
            bot_entry.delete(0, tk.END)
            refresh_listbox()

        def remove_selected():
            sel = listbox.curselection()
            if not sel:
                return
            for idx in reversed(sel):
                name = listbox.get(idx)
                self.ignored_bots.discard(name)
            self.save_config()
            refresh_listbox()

        bot_entry.bind("<Return>", add_bot)
        tk.Button(entry_frame, text="Add", bg="#9147ff", fg="white", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=12, pady=3, command=add_bot, cursor="hand2").pack(side="right")

        btn_frame = tk.Frame(win, bg="#18181b", padx=15, pady=10)
        btn_frame.pack(fill="x")

        tk.Button(btn_frame, text="Remove Selected", bg="#eb0400", fg="white", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=10, pady=4, command=remove_selected, cursor="hand2").pack(side="left")
        tk.Button(btn_frame, text="Done", bg="#26262c", fg="#efeff1", font=("Segoe UI", 9),
                  relief="flat", padx=14, pady=4, command=win.destroy, cursor="hand2").pack(side="right")

        refresh_listbox()
    def set_status(self, text, color="#00f593"):
        self.root.after(0, lambda: self.status_label.config(text=text, fg=color))

    def helix_request(self, endpoint, params=None):
        client_id = self.client_id_entry.get().strip()
        token = self.token_entry.get().strip().replace("oauth:", "")
        if not client_id or not token:
            return None, "No Auth"

        url = "/".join(["https:/", "api.twitch.tv", "helix", endpoint.lstrip("/")])
        headers = {
            "Client-ID": client_id,
            "Authorization": f"Bearer {token}"
        }
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=10, verify=certifi.where())
            if resp.status_code != 200:
                return None, f"HTTP {resp.status_code}"
            return resp.json(), None
        except Exception as e:
            return None, str(e)

    def test_auth(self):
        ch = self.channel_entry.get().strip().lower().lstrip("#")
        if not ch:
            messagebox.showwarning("Missing Channel", "Enter your Twitch channel name first.")
            return
        self.save_config()

        def worker():
            res, err = self.helix_request("users", {"login": ch})
            if err or not res or not res.get("data"):
                self.root.after(0, lambda: messagebox.showerror("Auth Failed", f"Could not verify channel/token:\n{err or 'Channel not found'}"))
                return
            bid = next(iter(res["data"]))["id"]
            chat_res, chat_err = self.helix_request("chat/chatters", {"broadcaster_id": bid, "moderator_id": bid, "first": 5})
            if chat_err:
                self.root.after(0, lambda: messagebox.showwarning("Partial Auth", f"Connected to {ch}, but Get Chatters failed:\n{chat_err}\n\nMake sure you own or mod #{ch} and checked moderator:read:chatters."))
            else:
                total = chat_res.get("total", len(chat_res.get("data", [])))
                self.root.after(0, lambda: messagebox.showinfo("Success!", f"Connected to #{ch}!\nTwitch sees {total} users currently in chat."))

        threading.Thread(target=worker, daemon=True).start()

    def fetch_followers(self):
        if not self.broadcaster_id:
            return
        new_followers = set()
        cursor = None
        while self.running:
            params = {"broadcaster_id": self.broadcaster_id, "first": 100}
            if cursor:
                params["after"] = cursor
            res, err = self.helix_request("channels/followers", params)
            if err or not res or "data" not in res:
                return
            for item in res["data"]:
                new_followers.add(item["user_login"].lower())
            cursor = res.get("pagination", {}).get("cursor")
            if not cursor:
                break
        self.followers = new_followers
        self.followers_loaded = True

    def fetch_channel_roles(self):
        user_res, err = self.helix_request("users", {"login": self.channel})
        if err or not user_res or not user_res.get("data"):
            return err or "Channel not found"

        first_user = next(iter(user_res["data"]))
        self.broadcaster_id = first_user["id"]

        mods_res, _ = self.helix_request("moderation/mods", {"broadcaster_id": self.broadcaster_id, "first": 100})
        if mods_res and "data" in mods_res:
            self.mods = {m["user_login"].lower() for m in mods_res["data"]}

        vips_res, _ = self.helix_request("channels/vips", {"broadcaster_id": self.broadcaster_id, "first": 100})
        if vips_res and "data" in vips_res:
            self.vips = {v["user_login"].lower() for v in vips_res["data"]}

        self.fetch_followers()
        return None

    def get_badge(self, username):
        if username == self.channel:
            return "Streamer"
        if username in self.mods:
            return "MOD"
        if username in self.vips:
            return "VIP"
        return "Viewer"

    def is_non_follower(self, username):
        if not self.followers_loaded or username == self.channel:
            return False
        return username not in self.followers

    def get_following_text(self, username):
        if username == self.channel:
            return "Streamer"
        if not self.followers_loaded:
            return "-"
        return "Yes" if username in self.followers else "No"

    def send_discord_non_follower(self, username, channel_name, is_test=False):
        if not self.discord_enabled or not self.discord_webhook:
            return

        badge = self.get_badge(username)
        joined_time = self.now_12hr()
        profile_url = "/".join(["https:/", "www.twitch.tv", username])

        payload = {
            "username": "Twitch Lurker Monitor",
            "embeds": [
                {
                    "title": "Test Alert: Non-Follower Joined Chat" if is_test else "Non-Follower Joined Chat",
                    "description": f"**[{username}]({profile_url})** entered **#{channel_name}** without following.",
                    "color": 15401984,
                    "fields": [
                        {"name": "Badge", "value": badge, "inline": True},
                        {"name": "Following", "value": "No", "inline": True},
                        {"name": "Time Joined", "value": joined_time, "inline": True}
                    ]
                }
            ]
        }

        def _post():
            try:
                requests.post(self.discord_webhook, json=payload, timeout=8, verify=certifi.where())
            except Exception:
                pass

        threading.Thread(target=_post, daemon=True).start()

    def play_alert_sound(self):
        def _play():
            try:
                if self.custom_wav and os.path.exists(self.custom_wav):
                    winsound.PlaySound(self.custom_wav, winsound.SND_FILENAME | winsound.SND_ASYNC)
                else:
                    winsound.Beep(880, 140)
                    winsound.Beep(1175, 200)
            except Exception:
                pass
        threading.Thread(target=_play, daemon=True).start()

    def play_non_follower_sound(self):
        def _play():
            try:
                if self.non_fol_wav and os.path.exists(self.non_fol_wav):
                    winsound.PlaySound(self.non_fol_wav, winsound.SND_FILENAME | winsound.SND_ASYNC)
                else:
                    winsound.Beep(440, 160)
                    winsound.Beep(330, 220)
            except Exception:
                pass
        threading.Thread(target=_play, daemon=True).start()

    def test_vip_mod_alert(self):
        if self.sound_var.get():
            self.play_alert_sound()
        if self.popup_var.get():
            ch_display = self.channel or self.channel_entry.get().strip().lower().lstrip("#") or "your_channel"
            self.show_toast_popup("test_vip_user", "VIP", ch_display)

    def trigger_vip_mod_alert(self, username, badge):
        if username in self.alerted_users or badge not in ("MOD", "VIP"):
            return
        self.alerted_users.add(username)

        if self.sound_var.get():
            self.play_alert_sound()

        if self.popup_var.get():
            self.root.after(0, lambda: self.show_toast_popup(username, badge, self.channel))

    def trigger_non_follower_alert(self, username):
        if username in self.alerted_non_followers:
            return
        if not self.is_non_follower(username):
            return
        self.alerted_non_followers.add(username)

        self.send_discord_non_follower(username, self.channel)

        if not self.non_fol_var.get():
            return

        if self.sound_var.get():
            self.play_non_follower_sound()

        if self.popup_var.get():
            self.root.after(0, lambda: self.show_toast_popup(username, "NON-FOLLOWER", self.channel, is_warning=True))

    def show_toast_popup(self, username, badge, channel_name, is_warning=False):
        toast = tk.Toplevel(self.root)
        toast.overrideredirect(True)
        toast.attributes("-topmost", True)
        toast.configure(bg="#eb0400" if is_warning else "#9147ff")

        x = self.root.winfo_rootx() + self.root.winfo_width() - 310
        y = self.root.winfo_rooty() + (130 if is_warning else 50)
        toast.geometry(f"290x70+{x}+{y}")

        inner = tk.Frame(toast, bg="#1f1f23", padx=12, pady=8)
        inner.pack(fill="both", expand=True, padx=2, pady=2)

        if is_warning:
            color = "#ff6b6b"
        elif badge == "MOD":
            color = "#00f593"
        else:
            color = "#ff69b4"

        tk.Label(inner, text=f"{badge} JOINED CHAT!", bg="#1f1f23", fg=color, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(inner, text=f"{username} just entered #{channel_name}", bg="#1f1f23", fg="#efeff1", font=("Segoe UI", 10)).pack(anchor="w")

        toast.after(5000, toast.destroy)
    @staticmethod
    def now_12hr():
        return datetime.datetime.now().strftime("%I:%M:%S %p").lstrip("0")

    def toggle_monitoring(self):
        if not self.running:
            ch = self.channel_entry.get().strip().lower().lstrip("#")
            if not ch:
                messagebox.showwarning("Missing Channel", "Please enter a Twitch channel name.")
                return
            self.save_config()
            self.channel = ch
            self.broadcaster_id = ""
            self.followers.clear()
            self.followers_loaded = False
            self.users.clear()
            self.alerted_users.clear()
            self.alerted_non_followers.clear()
            self.running = True
            self.start_btn.config(text="Stop Monitoring", bg="#eb0400")
            self.channel_entry.config(state="disabled")
            self.set_status(f"Status: Connecting to #{self.channel}...", "#00f593")

            threading.Thread(target=self.startup_worker, daemon=True).start()
        else:
            self.running = False
            if self.sock:
                try:
                    self.sock.close()
                except Exception:
                    pass
            now = time.time()
            now_str = self.now_12hr()
            with self.lock:
                for u in self.users.values():
                    if u["present"]:
                        u["accumulated"] += now - u["last_join_ts"]
                        u["present"] = False
                        u["last_left"] = now_str
            self.start_btn.config(text="Start Monitoring", bg="#9147ff")
            self.channel_entry.config(state="normal")
            self.set_status("Status: Stopped", "#adadb8")

    def startup_worker(self):
        client_id = self.client_id_entry.get().strip()
        token = self.token_entry.get().strip()
        if not client_id or not token:
            self.set_status(f"Status: Connected to #{self.channel} (Public IRC Active)", "#00f593")
        else:
            err = self.fetch_channel_roles()
            if self.broadcaster_id:
                self.set_status(f"Status: Connected to #{self.channel} (Helix API + IRC Active)", "#00f593")
            else:
                self.set_status(f"Status: Public IRC Active (Helix Warning: {err})", "#ffaa00")

        threading.Thread(target=self.irc_worker, daemon=True).start()
        threading.Thread(target=self.api_poller, daemon=True).start()

    def record_join(self, username):
        if not username or username.startswith("justinfan") or username in self.ignored_bots:
            return
        badge = self.get_badge(username)
        now = time.time()
        now_str = self.now_12hr()
        with self.lock:
            if username not in self.users:
                self.users[username] = {
                    "username": username,
                    "badge": badge,
                    "present": True,
                    "returned": False,
                    "first_joined": now_str,
                    "last_left": "-",
                    "last_join_ts": now,
                    "last_msg_ts": 0.0,
                    "accumulated": 0.0,
                    "messages": 0
                }
            elif not self.users[username]["present"]:
                self.users[username]["present"] = True
                self.users[username]["returned"] = True
                self.users[username]["last_join_ts"] = now
            self.users[username]["badge"] = badge

        self.trigger_vip_mod_alert(username, badge)
        self.trigger_non_follower_alert(username)

    def record_part(self, username):
        if not username or username in self.ignored_bots:
            return
        now = time.time()
        now_str = self.now_12hr()
        with self.lock:
            if username in self.users and self.users[username]["present"]:
                self.users[username]["accumulated"] += now - self.users[username]["last_join_ts"]
                self.users[username]["present"] = False
                self.users[username]["last_left"] = now_str

    def record_message(self, username):
        if not username or username in self.ignored_bots:
            return
        self.record_join(username)
        now = time.time()
        with self.lock:
            if username in self.users:
                self.users[username]["messages"] += 1
                self.users[username]["last_msg_ts"] = now

    def irc_worker(self):
        use_auth = True
        while self.running:
            try:
                self.sock = socket.socket()
                self.sock.settimeout(15)
                self.sock.connect(("irc.chat.twitch.tv", 6667))
                self.sock.send(b"CAP REQ :twitch.tv/membership twitch.tv/tags\r\n")

                token = self.token_entry.get().strip().replace("oauth:", "")
                if token and use_auth:
                    self.sock.send(f"PASS oauth:{token}\r\n".encode())
                    self.sock.send(f"NICK {self.channel}\r\n".encode())
                else:
                    self.sock.send(b"PASS SCHMOOPIIE\r\n")
                    self.sock.send(f"NICK justinfan{int(time.time()) % 90000 + 10000}\r\n".encode())

                self.sock.send(f"JOIN #{self.channel}\r\n".encode())

                buffer = ""
                while self.running:
                    try:
                        data = self.sock.recv(4096).decode("utf-8", errors="ignore")
                        if not data:
                            break
                        if "Login authentication failed" in data:
                            use_auth = False
                            break
                        buffer += data
                        while "\r\n" in buffer:
                            line, _, buffer = buffer.partition("\r\n")
                            self.parse_irc_line(line)
                    except socket.timeout:
                        continue
            except Exception:
                if self.running:
                    time.sleep(2)
    def parse_irc_line(self, line):
        if line.startswith("PING"):
            self.sock.send(b"PONG :tmi.twitch.tv\r\n")
            return

        if line.startswith("@"):
            tags_part, _, line = line.partition(" ")
            if "!" in line:
                bang_left, _, _ = line.partition("!")
                u = bang_left.lstrip(":").lower()
                if "moderator=1" in tags_part:
                    self.mods.add(u)
                if "vip/1" in tags_part:
                    self.vips.add(u)

        prefix, sep, rest = line.partition(" ")
        if not sep:
            return
        command, _, _ = rest.partition(" ")

        if "!" in prefix:
            bang_left, _, _ = prefix.partition("!")
            username = bang_left.lstrip(":").lower()
            if command == "JOIN":
                self.record_join(username)
            elif command == "PART":
                self.record_part(username)
            elif command == "PRIVMSG":
                self.record_message(username)
        elif command == "353":
            if ":" in line:
                _, _, names_part = line.rpartition(":")
                for name in names_part.strip().split(" "):
                    self.record_join(name.lower())

    def api_poller(self):
        poll_count = 0
        while self.running:
            if not self.broadcaster_id:
                client_id = self.client_id_entry.get().strip()
                token = self.token_entry.get().strip()
                if client_id and token:
                    err = self.fetch_channel_roles()
                    if self.broadcaster_id:
                        self.set_status(f"Status: Connected to #{self.channel} (Helix API + IRC Active)", "#00f593")
                    else:
                        self.set_status(f"Status: Retrying Helix API ({err})...", "#ffaa00")

            # Refresh followers every 60s (12 loops x 5s)
            if self.broadcaster_id and poll_count % 12 == 0:
                self.fetch_followers()
            poll_count += 1

            current_set = set()
            if self.broadcaster_id:
                cursor = None
                while True:
                    params = {"broadcaster_id": self.broadcaster_id, "moderator_id": self.broadcaster_id, "first": 1000}
                    if cursor:
                        params["after"] = cursor
                    res, err = self.helix_request("chat/chatters", params)
                    if err:
                        self.set_status(f"Status: Chatter Poll Error ({err})", "#ffaa00")
                        break
                    if not res or "data" not in res:
                        break
                    for item in res["data"]:
                        login = item["user_login"].lower()
                        if login not in self.ignored_bots:
                            current_set.add(login)
                    cursor = res.get("pagination", {}).get("cursor")
                    if not cursor:
                        break

            if current_set:
                for user in current_set:
                    self.record_join(user)
                with self.lock:
                    tracked = list(self.users.keys())
                for user in tracked:
                    if user not in current_set:
                        self.record_part(user)

            for _ in range(5):
                if not self.running:
                    break
                time.sleep(1)

    @staticmethod
    def format_duration(seconds):
        seconds = int(seconds)
        h, rem = divmod(seconds, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    @staticmethod
    def get_activity(u, now):
        if u["messages"] == 0:
            return "Lurker"
        if (now - u["last_msg_ts"]) >= IDLE_TIMEOUT_SEC:
            return "Idle"
        return "Chatter"

    @staticmethod
    def get_status_text(u):
        if not u["present"]:
            return "Left"
        return "Returned" if u.get("returned") else "In Chat"

    def update_ui_loop(self):
        query = self.search_var.get().strip().lower()
        now = time.time()

        with self.lock:
            snapshot = []
            active_count = 0
            lurker_count = 0
            chatter_count = 0
            idle_count = 0
            non_follower_count = 0

            for u in self.users.values():
                if u["username"] in self.ignored_bots:
                    continue
                total_sec = u["accumulated"] + (now - u["last_join_ts"] if u["present"] else 0)
                activity = self.get_activity(u, now)
                status_text = self.get_status_text(u)
                following_text = self.get_following_text(u["username"])
                non_fol = self.is_non_follower(u["username"])

                if u["present"]:
                    active_count += 1
                    if activity == "Lurker":
                        lurker_count += 1
                    elif activity == "Idle":
                        idle_count += 1
                    else:
                        chatter_count += 1
                    if non_fol:
                        non_follower_count += 1

                search_blob = f"{u['username']} {u['badge']} {following_text} {status_text} {activity}".lower()
                if query and query not in search_blob:
                    continue

                snapshot.append((
                    u["username"],
                    u["badge"],
                    following_text,
                    status_text,
                    u["first_joined"],
                    u["last_left"],
                    self.format_duration(total_sec),
                    u["messages"],
                    activity,
                    total_sec,
                    non_fol
                ))

        snapshot.sort(key=lambda x: (x[3] in ("In Chat", "Returned"), x[1] in ("Streamer", "MOD", "VIP"), x[9]), reverse=True)

        selected = self.tree.selection()
        selected_user = None
        if selected:
            first_sel = next(iter(selected))
            vals = self.tree.item(first_sel).get("values")
            if vals:
                selected_user = next(iter(vals))

        self.tree.delete(*self.tree.get_children())
        for row in snapshot:
            u_name, badge, fol_txt, status, joined, left, dur, msgs, role, _, non_fol = row
            row_tags = ("non_follower",) if non_fol else ()
            item_id = self.tree.insert("", "end", values=(u_name, badge, fol_txt, status, joined, left, dur, msgs, role), tags=row_tags)
            if selected_user and u_name == selected_user:
                self.tree.selection_set(item_id)

        self.counts_label.config(
            text=f"Active: {active_count}  |  Lurkers: {lurker_count}  |  Chatters: {chatter_count}  |  Idle: {idle_count}  |  Non-Followers: {non_follower_count}  |  Total: {len(self.users)}"
        )

        self.root.after(1000, self.update_ui_loop)

    def sort_column(self, col, reverse):
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        if col == "messages":
            items.sort(key=lambda t: int(next(iter(t))), reverse=reverse)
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
            writer.writerow(["Username", "Badge", "Following", "Status", "First Joined", "Last Left", "Time in Chat", "Messages", "Activity"])
            for u in self.users.values():
                if u["username"] in self.ignored_bots:
                    continue
                total_sec = u["accumulated"] + (now - u["last_join_ts"] if u["present"] else 0)
                writer.writerow([
                    u["username"],
                    u["badge"],
                    self.get_following_text(u["username"]),
                    self.get_status_text(u),
                    u["first_joined"],
                    u["last_left"],
                    self.format_duration(total_sec),
                    u["messages"],
                    self.get_activity(u, now)
                ])
        messagebox.showinfo("Exported", "Session data saved successfully!")

if __name__ == "__main__":
    root = tk.Tk()
    app = TwitchLurkerMonitor(root)
    root.mainloop()
