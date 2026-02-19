import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import subprocess
import threading
import time
import os
import schedule

# ─── Color Palette ───────────────────────────────────────────
BG        = "#0d1117"
CARD      = "#161b22"
BORDER    = "#30363d"
ACCENT    = "#238636"
ACCENT_HV = "#2ea043"
RED       = "#da3633"
TEXT      = "#e6edf3"
MUTED     = "#8b949e"
INPUT_BG  = "#21262d"
BLUE      = "#1f6feb"
YELLOW    = "#d29922"

running          = False
scheduler_thread = None


# ─── Core Logic ──────────────────────────────────────────────
def run_git(cmd, cwd, env=None):
    result = subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True,
        env={**os.environ, **(env or {})}
    )
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def do_push(cfg, log_widget):
    path    = cfg["repo_path"]
    branch  = cfg["branch"] or "main"
    msg     = cfg["commit_msg"] or "Auto-commit: {timestamp}"
    token   = cfg["token"]
    remote  = cfg["remote"] or "origin"
    files   = cfg["files"]          # list of selected file paths (empty = all)

    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    msg = msg.replace("{timestamp}", timestamp)

    def out(line, color=TEXT):
        log_widget.config(state="normal")
        log_widget.insert("end", line + "\n", color)
        log_widget.see("end")
        log_widget.config(state="disabled")

    # --- inject token into remote URL ---
    code2, url, _ = run_git(["git", "remote", "get-url", remote], cwd=path)
    if "github.com" in url:
        auth_url = url.replace("https://", f"https://{token}@")
    else:
        auth_url = None

    env_extra = {"GIT_TERMINAL_PROMPT": "0"}

    # --- stage: specific files or all ---
    if files:
        stage_cmd = ["git", "add"] + files
    else:
        stage_cmd = ["git", "add", "-A"]

    # --- check for changes ---
    code, stdout, _ = run_git(["git", "status", "--porcelain"], cwd=path)
    if not stdout:
        out(f"[{timestamp}]  No changes detected.", "muted")
        return

    code, _, err = run_git(stage_cmd, cwd=path)
    if code != 0:
        out(f"[{timestamp}]  git add failed: {err}", "red"); return

    # --- commit ---
    code, _, err = run_git(["git", "commit", "-m", msg], cwd=path)
    if code != 0:
        out(f"[{timestamp}]  commit failed: {err}", "red"); return
    out(f"[{timestamp}]  Committed: {msg}", "green")

    # --- push ---
    push_cmd = ["git", "push", auth_url if auth_url else remote, branch]
    code, stdout, err = run_git(push_cmd, cwd=path, env=env_extra)
    if code == 0:
        out(f"[{timestamp}]  ✓ Pushed to {remote}/{branch}", "green")
    else:
        out(f"[{timestamp}]  ✗ Push failed: {err}", "red")


# ─── GUI ─────────────────────────────────────────────────────
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("AutoGit Push")
        self.geometry("820x720")
        self.configure(bg=BG)
        self.resizable(True, True)
        self._selected_files = []   # list of absolute paths
        self._build_ui()

    # ── widget helpers ────────────────────────────────────────
    def _lbl(self, parent, text, size=10, color=MUTED, **kw):
        return tk.Label(parent, text=text, bg=CARD, fg=color,
                        font=("Consolas", size), **kw)

    def _entry(self, parent, show=None, width=34):
        return tk.Entry(parent, bg=INPUT_BG, fg=TEXT, insertbackground=TEXT,
                        relief="flat", font=("Consolas", 11),
                        highlightthickness=1, highlightbackground=BORDER,
                        highlightcolor=BLUE, show=show, width=width)

    def _labeled_entry(self, parent, label_text, attr, placeholder="", show=None):
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label_text, bg=CARD, fg=MUTED,
                 font=("Consolas", 10), width=18, anchor="w").pack(side="left")
        e = self._entry(row, show=show)
        e.insert(0, placeholder)
        e.pack(side="left", fill="x", expand=True)
        setattr(self, attr, e)

    # ── build UI ──────────────────────────────────────────────
    def _build_ui(self):
        # Header
        hdr = tk.Frame(self, bg=BG)
        hdr.pack(fill="x", padx=24, pady=(18, 6))
        tk.Label(hdr, text="⬡ AutoGit", bg=BG, fg=TEXT,
                 font=("Consolas", 20, "bold")).pack(side="left")
        tk.Label(hdr, text="Automated GitHub Push System", bg=BG, fg=MUTED,
                 font=("Consolas", 10)).pack(side="left", padx=12, pady=6)

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x", padx=24, pady=(0, 12))

        # Scrollable canvas
        canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        scroll = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True, padx=(24, 0))

        form = tk.Frame(canvas, bg=BG)
        win_id = canvas.create_window((0, 0), window=form, anchor="nw")
        form.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(
            win_id, width=e.width))
        canvas.bind_all("<MouseWheel>",
                        lambda e: canvas.yview_scroll(int(-1*(e.delta/120)), "units"))

        self._build_form(form)

    def _card(self, parent, title):
        f = tk.Frame(parent, bg=CARD, padx=20, pady=14,
                     highlightthickness=1, highlightbackground=BORDER)
        f.pack(fill="x", pady=6)
        tk.Label(f, text=title, bg=CARD, fg=ACCENT,
                 font=("Consolas", 10, "bold")).pack(anchor="w", pady=(0, 8))
        return f

    def _build_form(self, parent):

        # ── 1. Repository ────────────────────────────────────
        c1 = self._card(parent, "📁  Repository")

        repo_row = tk.Frame(c1, bg=CARD)
        repo_row.pack(fill="x", pady=3)
        tk.Label(repo_row, text="Repo Path", bg=CARD, fg=MUTED,
                 font=("Consolas", 10), width=18, anchor="w").pack(side="left")
        self.repo_path = self._entry(repo_row)
        self.repo_path.pack(side="left", fill="x", expand=True, padx=(0, 6))
        tk.Button(repo_row, text="Browse", bg=INPUT_BG, fg=TEXT,
                  relief="flat", font=("Consolas", 9),
                  activebackground=BORDER, activeforeground=TEXT,
                  cursor="hand2", command=self._browse_repo).pack(side="left")

        self._labeled_entry(c1, "Branch",         "branch",     "main")
        self._labeled_entry(c1, "Remote Name",    "remote",     "origin")
        self._labeled_entry(c1, "Commit Message", "commit_msg", "Auto-commit: {timestamp}")

        # ── 2. File Selection ────────────────────────────────
        c2 = self._card(parent, "�  File Selection  (leave empty to push ALL changes)")

        file_btn_row = tk.Frame(c2, bg=CARD)
        file_btn_row.pack(fill="x", pady=(0, 6))
        tk.Button(file_btn_row, text="+ Add Files", bg=BLUE, fg="white",
                  relief="flat", font=("Consolas", 9, "bold"),
                  activebackground="#388bfd", activeforeground="white",
                  cursor="hand2", padx=10, pady=4,
                  command=self._add_files).pack(side="left", padx=(0, 6))
        tk.Button(file_btn_row, text="+ Add Folder", bg=BLUE, fg="white",
                  relief="flat", font=("Consolas", 9, "bold"),
                  activebackground="#388bfd", activeforeground="white",
                  cursor="hand2", padx=10, pady=4,
                  command=self._add_folder).pack(side="left", padx=(0, 12))
        tk.Button(file_btn_row, text="✕ Clear All", bg=INPUT_BG, fg=MUTED,
                  relief="flat", font=("Consolas", 9),
                  activebackground=BORDER, activeforeground=TEXT,
                  cursor="hand2", padx=10, pady=4,
                  command=self._clear_files).pack(side="left")

        # file list box
        list_frame = tk.Frame(c2, bg=INPUT_BG, highlightthickness=1,
                              highlightbackground=BORDER)
        list_frame.pack(fill="x", pady=(0, 4))

        self.file_listbox = tk.Listbox(
            list_frame, bg=INPUT_BG, fg=TEXT, font=("Consolas", 9),
            relief="flat", height=5, selectmode=tk.EXTENDED,
            activestyle="none", highlightthickness=0,
            selectbackground=BLUE, selectforeground="white")
        self.file_listbox.pack(side="left", fill="x", expand=True)

        lb_scroll = ttk.Scrollbar(list_frame, orient="vertical",
                                  command=self.file_listbox.yview)
        lb_scroll.pack(side="right", fill="y")
        self.file_listbox.configure(yscrollcommand=lb_scroll.set)

        rm_row = tk.Frame(c2, bg=CARD)
        rm_row.pack(fill="x")
        tk.Button(rm_row, text="Remove Selected", bg=INPUT_BG, fg=MUTED,
                  relief="flat", font=("Consolas", 9),
                  activebackground=BORDER, activeforeground=TEXT,
                  cursor="hand2", padx=8, pady=3,
                  command=self._remove_selected).pack(side="left")
        self._lbl(rm_row, "  (Ctrl+click to multi-select)", 9).pack(side="left")
        # override bg since outside CARD ctx
        rm_row.configure(bg=CARD)

        # ── 3. GitHub Auth ───────────────────────────────────
        c3 = self._card(parent, "🔑  GitHub Auth  —  Personal Access Token  (REQUIRED)")

        token_row = tk.Frame(c3, bg=CARD)
        token_row.pack(fill="x", pady=3)
        tk.Label(token_row, text="Token / PAT", bg=CARD, fg=YELLOW,
                 font=("Consolas", 10, "bold"), width=18, anchor="w").pack(side="left")
        self.token = self._entry(token_row, show="•")
        self.token.pack(side="left", fill="x", expand=True)

        # show/hide toggle
        self._show_token = False
        tk.Button(token_row, text="👁", bg=INPUT_BG, fg=TEXT,
                  relief="flat", font=("Consolas", 10),
                  activebackground=BORDER, activeforeground=TEXT,
                  cursor="hand2", padx=6,
                  command=self._toggle_token).pack(side="left", padx=(6, 0))

        tk.Label(c3,
                 text="⚠  Push is blocked until a valid PAT is entered.\n"
                      "   Generate at: github.com → Settings → Developer settings → PAT → Tokens (classic)",
                 bg=CARD, fg=YELLOW, font=("Consolas", 9),
                 justify="left").pack(anchor="w", pady=(6, 0))

        # ── 4. Schedule ──────────────────────────────────────
        c4 = self._card(parent, "⏱  Schedule")
        sch_row = tk.Frame(c4, bg=CARD)
        sch_row.pack(fill="x", pady=3)
        tk.Label(sch_row, text="Push every", bg=CARD, fg=MUTED,
                 font=("Consolas", 10), width=18, anchor="w").pack(side="left")
        self.interval = self._entry(sch_row, width=8)
        self.interval.insert(0, "30")
        self.interval.pack(side="left")
        tk.Label(sch_row, text=" minutes", bg=CARD, fg=TEXT,
                 font=("Consolas", 10)).pack(side="left")

        # ── Buttons ──────────────────────────────────────────
        btn_row = tk.Frame(parent, bg=BG)
        btn_row.pack(fill="x", pady=10)

        self.start_btn = tk.Button(
            btn_row, text="▶  Start Auto-Push",
            bg=ACCENT, fg="white", activebackground=ACCENT_HV,
            activeforeground="white", relief="flat",
            font=("Consolas", 11, "bold"), cursor="hand2", padx=20, pady=8,
            command=self._start)
        self.start_btn.pack(side="left", padx=(0, 8))

        self.stop_btn = tk.Button(
            btn_row, text="■  Stop",
            bg=RED, fg="white", activebackground="#f85149",
            activeforeground="white", relief="flat",
            font=("Consolas", 11, "bold"), cursor="hand2", padx=20, pady=8,
            state="disabled", command=self._stop)
        self.stop_btn.pack(side="left", padx=(0, 8))

        tk.Button(
            btn_row, text="▷  Push Once Now",
            bg=BLUE, fg="white", activebackground="#388bfd",
            activeforeground="white", relief="flat",
            font=("Consolas", 11, "bold"), cursor="hand2", padx=20, pady=8,
            command=self._push_once).pack(side="left")

        # ── Activity Log ─────────────────────────────────────
        log_card = tk.Frame(parent, bg=CARD, padx=20, pady=14,
                            highlightthickness=1, highlightbackground=BORDER)
        log_card.pack(fill="both", expand=True, pady=6)
        tk.Label(log_card, text="📋  Activity Log", bg=CARD, fg=ACCENT,
                 font=("Consolas", 10, "bold")).pack(anchor="w", pady=(0, 8))

        self.log = scrolledtext.ScrolledText(
            log_card, height=10, bg=INPUT_BG, fg=TEXT,
            font=("Consolas", 10), relief="flat", state="disabled",
            insertbackground=TEXT)
        self.log.pack(fill="both", expand=True)
        self.log.tag_config("green",  foreground="#3fb950")
        self.log.tag_config("red",    foreground="#f85149")
        self.log.tag_config("muted",  foreground=MUTED)
        self.log.tag_config("yellow", foreground=YELLOW)

        self._log("  AutoGit ready. Fill in the fields and press Start.", "muted")

    # ── file selection helpers ────────────────────────────────
    def _add_files(self):
        paths = filedialog.askopenfilenames(title="Select files to include")
        for p in paths:
            if p not in self._selected_files:
                self._selected_files.append(p)
                self.file_listbox.insert("end", p)

    def _add_folder(self):
        folder = filedialog.askdirectory(title="Select folder to include")
        if folder and folder not in self._selected_files:
            self._selected_files.append(folder)
            self.file_listbox.insert("end", folder)

    def _clear_files(self):
        self._selected_files.clear()
        self.file_listbox.delete(0, "end")

    def _remove_selected(self):
        indices = list(self.file_listbox.curselection())
        for i in reversed(indices):
            self.file_listbox.delete(i)
            self._selected_files.pop(i)

    def _toggle_token(self):
        self._show_token = not self._show_token
        self.token.config(show="" if self._show_token else "•")

    def _browse_repo(self):
        path = filedialog.askdirectory(title="Select Git repository folder")
        if path:
            self.repo_path.delete(0, "end")
            self.repo_path.insert(0, path)

    # ── log helper ───────────────────────────────────────────
    def _log(self, msg, tag=None):
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n", tag or "")
        self.log.see("end")
        self.log.config(state="disabled")

    # ── collect & validate config ─────────────────────────────
    def _cfg(self):
        return {
            "repo_path":  self.repo_path.get().strip(),
            "branch":     self.branch.get().strip(),
            "remote":     self.remote.get().strip(),
            "commit_msg": self.commit_msg.get().strip(),
            "token":      self.token.get().strip(),
            "files":      list(self._selected_files),
        }

    def _validate(self, cfg):
        if not cfg["repo_path"]:
            messagebox.showerror("Missing", "Repo Path is required."); return False
        if not os.path.isdir(cfg["repo_path"]):
            messagebox.showerror("Invalid", "Repo Path does not exist."); return False
        if not os.path.isdir(os.path.join(cfg["repo_path"], ".git")):
            messagebox.showerror("Not a Repo",
                                 "Directory is not a git repository."); return False
        # ── PAT required ──────────────────────────────────────
        if not cfg["token"]:
            messagebox.showerror(
                "Token Required",
                "A GitHub Personal Access Token (PAT) is required.\n\n"
                "Without it, push access is blocked.\n\n"
                "Generate one at:\ngithub.com → Settings → Developer settings → "
                "Personal access tokens → Tokens (classic)"
            )
            return False
        return True

    # ── actions ───────────────────────────────────────────────
    def _push_once(self):
        cfg = self._cfg()
        if not self._validate(cfg): return
        scope = f"{len(cfg['files'])} file(s)" if cfg["files"] else "all changes"
        self._log(f"\n[{time.strftime('%H:%M:%S')}] Manual push triggered ({scope})…")
        threading.Thread(target=do_push, args=(cfg, self.log), daemon=True).start()

    def _start(self):
        global running, scheduler_thread
        cfg = self._cfg()
        if not self._validate(cfg): return

        try:
            interval = int(self.interval.get().strip())
            assert interval > 0
        except Exception:
            messagebox.showerror("Invalid", "Interval must be a positive integer.")
            return

        running = True
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self._log(f"\n  Auto-push started — every {interval} min.", "green")

        schedule.clear()
        schedule.every(interval).minutes.do(do_push, cfg, self.log)

        # immediate first push
        threading.Thread(target=do_push, args=(cfg, self.log), daemon=True).start()

        def loop():
            while running:
                schedule.run_pending()
                time.sleep(10)

        scheduler_thread = threading.Thread(target=loop, daemon=True)
        scheduler_thread.start()

    def _stop(self):
        global running
        running = False
        schedule.clear()
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self._log("  Auto-push stopped.", "red")


# ─── Entry point ─────────────────────────────────────────────
if __name__ == "__main__":
    app = App()
    app.mainloop()
