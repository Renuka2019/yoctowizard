"""Python desktop studio (tkinter) for git check → fetch → deps → recipes."""

from __future__ import annotations

import argparse
import ctypes
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from yoctowizard.generator import KIRKSTONE_POKY
from yoctowizard.studio import (
    ARCH_CHOICES,
    check_packages_on_git,
    create_project,
    fulfill_requirement,
    group_projects,
    list_projects,
    package_inventory,
    parse_requirement_names,
    plan_requirement,
    security_report,
    security_report_for_projects,
    apply_approved_updates,
    USAGE_ORDER,
)
from yoctowizard.studio_splash import SplashScreen, load_icon

DEFAULT_SOURCES = Path("examples/mcp-sources")

# Short titles so group rows fit the left tree (full text stays in USAGE_LABELS).
GROUP_TITLE = {
    "boot": "Boot",
    "shell-core": "Shell / core",
    "lib": "Libraries",
    "admin": "Admin",
    "network": "Network",
    "package-management": "rpm / dnf",
    "build": "Build-time",
    "factory": "Factory",
    "other": "Other",
}


def _windows_dpi() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except OSError:
            pass


def run_studio(
    *,
    git_root: Path,
    output_root: Path,
    poky_path: str = KIRKSTONE_POKY,
    splash: bool = True,
) -> None:
    _windows_dpi()
    app = StudioApp(git_root=git_root, output_root=output_root, poky_path=poky_path, boot=not splash)
    if not splash:
        app.mainloop()
        return
    app.withdraw()
    screen = SplashScreen(app)
    app._splash = screen
    screen.set_status("Reading packages on git…")

    def job() -> tuple[list[dict], list[dict]]:
        app.after(0, lambda: screen.set_status("Reading packages on git…"))
        inventory = package_inventory(Path(app.git_var.get()))
        app.after(0, lambda: screen.set_status("Looking for generated projects…"))
        projects = list_projects(app.output_root)
        app.after(0, lambda: screen.set_status("Ready."))
        return inventory, projects

    def reveal(payload: tuple[list[dict], list[dict]] | None) -> None:
        def show() -> None:
            try:
                screen.dismiss()
            except tk.TclError:
                pass
            app._splash = None
            if payload:
                app._fill_git(payload[0])
                app._fill_projects(payload[1], announce=False)
            app.deiconify()
            app.lift()
            app.focus_force()

        screen.close_after(2.0, show)

    app._work("Starting studio…", job, reveal)
    app.mainloop()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="rocket-studio", description="Rocket Linux studio")
    parser.add_argument("-d", "--from-git", type=Path, default=DEFAULT_SOURCES)
    parser.add_argument("-o", "--output-root", type=Path, default=Path("output"))
    parser.add_argument("--poky-path", default=KIRKSTONE_POKY)
    parser.add_argument("--no-splash", action="store_true")
    args = parser.parse_args(argv)
    run_studio(
        git_root=args.from_git,
        output_root=args.output_root,
        poky_path=args.poky_path,
        splash=not args.no_splash,
    )


class StudioApp(tk.Tk):
    def __init__(
        self,
        *,
        git_root: Path,
        output_root: Path,
        poky_path: str,
        boot: bool = True,
    ) -> None:
        super().__init__()
        self.title("Rocket Linux studio")
        self.geometry("1280x800")
        self.minsize(1100, 680)
        self.git_root = git_root.resolve()
        self.output_root = output_root.resolve()
        self.poky_path = poky_path
        self._busy = False
        self._security_report: dict | None = None
        self._listed_projects: list[dict] = []
        self._inventory: list[dict] = []
        self._pkg_win: tk.Toplevel | None = None
        self.git_tree: ttk.Treeview | None = None
        self._photos: list = []
        icon = load_icon()
        if icon is not None:
            self._photos.append(icon)
            try:
                self.iconphoto(True, icon)
            except tk.TclError:
                pass
        self._build()
        if boot:
            self.after(50, self._boot)

    def _boot(self) -> None:
        self._work(
            "Reading git packages…",
            lambda: package_inventory(Path(self.git_var.get())),
            self._fill_git,
            then=self.refresh_projects,
        )

    def _build(self) -> None:
        pad = {"padx": 8, "pady": 6}
        outer = ttk.Frame(self, padding=10)
        outer.pack(fill=tk.BOTH, expand=True)

        req = ttk.LabelFrame(outer, text="Requirement", padding=8)
        req.pack(fill=tk.X, **pad)
        ttk.Label(req, text="Package names (space or comma separated)").grid(row=0, column=0, sticky="w")
        self.names = tk.Text(req, height=3, width=80)
        self.names.grid(row=1, column=0, columnspan=6, sticky="ew", pady=4)
        self.names.insert("1.0", "acl")

        ttk.Label(req, text="Git tree").grid(row=2, column=0, sticky="w")
        self.git_var = tk.StringVar(value=str(self.git_root))
        ttk.Entry(req, textvariable=self.git_var, width=50).grid(row=2, column=1, sticky="ew")
        ttk.Button(req, text="Browse", command=self._pick_git).grid(row=2, column=2)

        ttk.Label(req, text="New project folder").grid(row=3, column=0, sticky="w")
        self.out_var = tk.StringVar(value=str(self.output_root / "rocket_linux"))
        ttk.Entry(req, textvariable=self.out_var, width=50).grid(row=3, column=1, sticky="ew")
        ttk.Button(req, text="Browse", command=self._pick_out).grid(row=3, column=2)

        ttk.Label(req, text="Arch").grid(row=4, column=0, sticky="w")
        self.arch_var = tk.StringVar(value="x86_64")
        ttk.Combobox(req, textvariable=self.arch_var, values=ARCH_CHOICES, width=12, state="readonly").grid(
            row=4, column=1, sticky="w"
        )
        ttk.Label(req, text="Image name").grid(row=4, column=2, sticky="w", padx=(16, 4))
        self.image_var = tk.StringVar(value="rocket-linux")
        ttk.Entry(req, textvariable=self.image_var, width=22).grid(row=4, column=3, sticky="w")

        btns = ttk.Frame(req)
        btns.grid(row=5, column=0, columnspan=6, sticky="w", pady=8)
        ttk.Button(btns, text="1. Check git", command=self.refresh_git).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="Packages on git…", command=self._open_packages_window).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="2. Show dependencies", command=self.plan).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="3. Fetch missing onto git", command=self.fetch).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="4. Generate recipes / new project", command=self.create).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="5. Scan project CVEs", command=self.scan_project_security).pack(side=tk.LEFT, padx=4)
        req.columnconfigure(1, weight=1)

        self.status = tk.StringVar(value="BitBake still runs on Linux. This UI only prepares git + recipes.")
        self.status_lbl = ttk.Label(outer, textvariable=self.status, wraplength=1000, justify="left")
        self.status_lbl.pack(fill=tk.X)
        outer.bind("<Configure>", self._on_outer_resize, add="+")

        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill=tk.BOTH, expand=True, pady=6)
        dep_tab = ttk.Frame(self.tabs, padding=4)
        proj_tab = ttk.Frame(self.tabs, padding=4)
        sec_tab = ttk.Frame(self.tabs, padding=4)
        self.tabs.add(dep_tab, text="Runtime / build-time tree")
        self.tabs.add(sec_tab, text="Security fixes")
        self.tabs.add(proj_tab, text="Generated projects")

        self._dep_legend = ttk.Label(
            dep_tab,
            text="Runtime = Requires (on the image). Build-time = BuildRequires of that spec. Skipped = OE factory / *-native.",
            wraplength=520,
            justify="left",
        )
        self._dep_legend.pack(anchor="w", fill=tk.X)
        dep_tab.bind("<Configure>", self._on_dep_resize, add="+")
        dep_wrap = ttk.Frame(dep_tab)
        dep_wrap.pack(fill=tk.BOTH, expand=True)
        self.dep_tree = ttk.Treeview(
            dep_wrap,
            columns=("need", "version", "git", "via"),
            show="tree headings",
            height=16,
        )
        self.dep_tree.heading("#0", text="package")
        self.dep_tree.column("#0", width=240, minwidth=140, stretch=True)
        self.dep_tree.heading("need", text="need")
        self.dep_tree.column("need", width=90, minwidth=70, stretch=False)
        self.dep_tree.heading("version", text="version")
        self.dep_tree.column("version", width=90, minwidth=70, stretch=False)
        self.dep_tree.heading("git", text="on git")
        self.dep_tree.column("git", width=70, minwidth=50, stretch=False)
        self.dep_tree.heading("via", text="why")
        self.dep_tree.column("via", width=280, minwidth=140, stretch=True)
        self._attach_scroll(dep_wrap, self.dep_tree)
        self._show_dep_hint()

        self._sec_legend = ttk.Label(
            sec_tab,
            text="Each generated project is scanned for open CVEs on packages in that build. New CVE update = newer public src.rpm. Pull replaces spec+SOURCES on git.",
            wraplength=520,
            justify="left",
        )
        self._sec_legend.pack(anchor="w", fill=tk.X)
        sec_tab.bind("<Configure>", self._on_sec_resize, add="+")
        sec_wrap = ttk.Frame(sec_tab)
        sec_wrap.pack(fill=tk.BOTH, expand=True)
        self.sec_tree = ttk.Treeview(
            sec_wrap,
            columns=("version", "cve", "status", "where"),
            show="tree headings",
            height=10,
        )
        self.sec_tree.heading("#0", text="project / package")
        self.sec_tree.column("#0", width=240, minwidth=140, stretch=True)
        self.sec_tree.heading("version", text="version")
        self.sec_tree.column("version", width=90, minwidth=70, stretch=False)
        self.sec_tree.heading("cve", text="cve")
        self.sec_tree.column("cve", width=150, minwidth=100, stretch=False)
        self.sec_tree.heading("status", text="status")
        self.sec_tree.column("status", width=140, minwidth=90, stretch=False)
        self.sec_tree.heading("where", text="where")
        self.sec_tree.column("where", width=320, minwidth=160, stretch=True)
        self._attach_scroll(sec_wrap, self.sec_tree)
        sec_btns = ttk.Frame(sec_tab)
        sec_btns.pack(anchor="w", pady=4)
        ttk.Button(sec_btns, text="Scan generated projects", command=self.scan_project_security).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Button(sec_btns, text="Scan named packages", command=self.scan_security).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Button(sec_btns, text="Scan whole git tree", command=self.scan_security_all).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Button(
            sec_btns, text="Pull updated packages (CVE fixes)", command=self.approve_security_updates
        ).pack(side=tk.LEFT, padx=4)

        self._proj_legend = ttk.Label(
            proj_tab,
            text="Same image name with different arch/version appears as separate rows. CVE column fills after Scan generated projects.",
            wraplength=520,
            justify="left",
        )
        self._proj_legend.pack(anchor="w", fill=tk.X)
        proj_tab.bind("<Configure>", self._on_proj_resize, add="+")
        proj_wrap = ttk.Frame(proj_tab)
        proj_wrap.pack(fill=tk.BOTH, expand=True)
        self.proj_tree = ttk.Treeview(
            proj_wrap,
            columns=("name", "arch", "version", "cves", "kernel", "path"),
            show="headings",
            height=10,
        )
        for col, width in zip(
            ("name", "arch", "version", "cves", "kernel", "path"),
            (120, 80, 130, 150, 180, 280),
        ):
            self.proj_tree.heading(col, text=col)
            self.proj_tree.column(col, width=width, minwidth=70, stretch=True)
        self._attach_scroll(proj_wrap, self.proj_tree)
        ttk.Button(proj_tab, text="Refresh projects", command=self.refresh_projects).pack(
            anchor="w", pady=4
        )

        log_frame = ttk.LabelFrame(outer, text="Log", padding=4)
        log_frame.pack(fill=tk.BOTH, expand=False)
        self.log = tk.Text(log_frame, height=8, wrap=tk.WORD)
        self.log.pack(fill=tk.BOTH, expand=True)

    def _attach_scroll(self, parent: tk.Widget, tree: ttk.Treeview) -> None:
        vsb = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=tree.yview)
        hsb = ttk.Scrollbar(parent, orient=tk.HORIZONTAL, command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        parent.rowconfigure(0, weight=1)
        parent.columnconfigure(0, weight=1)

    def _on_outer_resize(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if getattr(self, "status_lbl", None) and event.widget is self.status_lbl.master:
            self.status_lbl.configure(wraplength=max(400, event.width - 24))

    def _on_dep_resize(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if event.widget is self._dep_legend.master:
            self._dep_legend.configure(wraplength=max(200, event.width - 16))

    def _on_sec_resize(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if event.widget is self._sec_legend.master:
            self._sec_legend.configure(wraplength=max(200, event.width - 16))

    def _on_proj_resize(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if event.widget is self._proj_legend.master:
            self._proj_legend.configure(wraplength=max(200, event.width - 16))

    def _pick_git(self) -> None:
        path = filedialog.askdirectory(initialdir=self.git_var.get())
        if path:
            self.git_var.set(path)
            self.git_root = Path(path)
            self.refresh_git()

    def _pick_out(self) -> None:
        path = filedialog.askdirectory(initialdir=self.out_var.get())
        if path:
            self.out_var.set(path)

    def _names(self) -> tuple[str, ...]:
        return parse_requirement_names(self.names.get("1.0", tk.END))

    def _say(self, text: str) -> None:
        self.log.insert(tk.END, text + "\n")
        self.log.see(tk.END)
        self.status.set(text.split("\n")[0])
        self.update_idletasks()

    def _work(self, label: str, fn, done, *, then=None) -> None:
        if self._busy:
            self._say("Still working — wait for the current step to finish.")
            return
        self._busy = True
        self.config(cursor="watch")
        self._say(label)

        def work() -> None:
            err = ""
            result = None
            try:
                result = fn()
            except Exception as exc:  # noqa: BLE001 — surface in UI
                err = str(exc)

            def finish() -> None:
                self._busy = False
                self.config(cursor="")
                if err:
                    splash = getattr(self, "_splash", None)
                    if splash is not None:
                        try:
                            splash.dismiss()
                        except tk.TclError:
                            pass
                        self._splash = None
                        self.deiconify()
                    messagebox.showerror("Studio", err)
                    self._say("Failed: " + err)
                    return
                done(result)
                if then:
                    then()

            self.after(0, finish)

        threading.Thread(target=work, daemon=True).start()

    def _fill(self, tree: ttk.Treeview, rows: list[tuple]) -> None:
        tree.delete(*tree.get_children())
        for row in rows:
            tree.insert("", tk.END, values=row)

    def _open_packages_window(self) -> None:
        if self._pkg_win is not None and self._pkg_win.winfo_exists():
            self._pkg_win.deiconify()
            self._pkg_win.lift()
            self._pkg_win.focus_force()
            self._render_git_tree()
            return
        win = tk.Toplevel(self)
        self._pkg_win = win
        win.title("Packages on git")
        win.geometry("1100x720")
        win.minsize(800, 500)
        icon = load_icon()
        if icon is not None:
            self._photos.append(icon)
            try:
                win.iconphoto(True, icon)
            except tk.TclError:
                pass
        pad = ttk.Frame(win, padding=10)
        pad.pack(fill=tk.BOTH, expand=True)
        self._pkg_legend = ttk.Label(
            pad,
            text="Green = on git. Orange = on git, no SOURCES. Red = not on git. Double-click a name to add it to the requirement box.",
            wraplength=1000,
            justify="left",
        )
        self._pkg_legend.pack(anchor="w", fill=tk.X, pady=(0, 6))
        git_wrap = ttk.Frame(pad)
        git_wrap.pack(fill=tk.BOTH, expand=True)
        self.git_tree = ttk.Treeview(
            git_wrap,
            columns=("git", "sources", "version", "summary"),
            show="tree headings",
            height=22,
        )
        self.git_tree.heading("#0", text="package / usage")
        self.git_tree.column("#0", width=280, minwidth=180, stretch=True)
        self.git_tree.heading("git", text="on git")
        self.git_tree.column("git", width=130, minwidth=90, stretch=False)
        self.git_tree.heading("sources", text="SOURCES")
        self.git_tree.column("sources", width=80, minwidth=70, stretch=False)
        self.git_tree.heading("version", text="version")
        self.git_tree.column("version", width=80, minwidth=60, stretch=False)
        self.git_tree.heading("summary", text="what it is")
        self.git_tree.column("summary", width=420, minwidth=200, stretch=True)
        self._attach_scroll(git_wrap, self.git_tree)
        self.git_tree.tag_configure("on_git", foreground="#0a6b0a")
        self.git_tree.tag_configure("no_sources", foreground="#9a5b00")
        self.git_tree.tag_configure("missing", foreground="#b42318")
        self.git_tree.bind("<Double-1>", self._add_package_from_tree)
        ttk.Button(pad, text="Refresh", command=self.refresh_git).pack(anchor="e", pady=(8, 0))
        win.protocol("WM_DELETE_WINDOW", self._close_packages_window)
        win.bind("<Configure>", self._on_pkg_resize, add="+")
        if self._inventory:
            self._render_git_tree()
        else:
            self.refresh_git()

    def _close_packages_window(self) -> None:
        if self._pkg_win is not None:
            try:
                self._pkg_win.destroy()
            except tk.TclError:
                pass
        self._pkg_win = None
        self.git_tree = None

    def _on_pkg_resize(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        legend = getattr(self, "_pkg_legend", None)
        if legend is None or event.widget is not self._pkg_win:
            return
        legend.configure(wraplength=max(400, event.width - 40))

    def _fill_git(self, rows: list[dict] | None) -> None:
        self._inventory = rows or []
        on_n = sum(1 for r in self._inventory if r.get("on_git"))
        miss_n = sum(1 for r in self._inventory if not r.get("on_git"))
        nosrc = sum(1 for r in self._inventory if r.get("on_git") and not r.get("has_sources"))
        self._say(
            f"Packages: {on_n} on git, {miss_n} not on git, {nosrc} on git without SOURCES. "
            "Click Packages on git… to open the list. Double-click a name to add it."
        )
        if self.git_tree is not None:
            try:
                if self.git_tree.winfo_exists():
                    self._render_git_tree()
            except tk.TclError:
                pass

    def _render_git_tree(self) -> None:
        tree = self.git_tree
        if tree is None:
            return
        rows = self._inventory
        tree.delete(*tree.get_children())
        grouped: dict[str, list[dict]] = {key: [] for key in USAGE_ORDER}
        for row in rows:
            key = row.get("usage") if row.get("usage") in grouped else "other"
            grouped[key].append(row)
        for key in USAGE_ORDER:
            items = grouped[key]
            if not items:
                continue
            here = sum(1 for r in items if r.get("on_git"))
            gone = len(items) - here
            title = GROUP_TITLE.get(key, key)
            if gone:
                heading = f"{title}  ({here} on git, {gone} missing)"
            else:
                heading = f"{title}  ({here} on git)"
            parent = tree.insert(
                "",
                tk.END,
                text=heading,
                values=("", "", "", ""),
                open=key in {"boot", "shell-core", "network", "package-management"},
            )
            for row in items:
                if not row.get("on_git"):
                    tag = "missing"
                elif not row.get("has_sources"):
                    tag = "no_sources"
                else:
                    tag = "on_git"
                tree.insert(
                    parent,
                    tk.END,
                    iid=f"pkg:{row['name']}",
                    text=row["name"],
                    values=(
                        row.get("git_label") or "",
                        "yes" if row.get("has_sources") else "no",
                        row.get("version") or "",
                        row.get("summary") or "",
                    ),
                    tags=(tag,),
                )

    def _add_package_from_tree(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if self.git_tree is None:
            return
        iid = self.git_tree.identify_row(event.y)
        if not iid.startswith("pkg:"):
            return
        name = iid[4:]
        current = parse_requirement_names(self.names.get("1.0", tk.END))
        if name in current:
            self._say(f"{name} is already in the requirement list.")
            return
        text = self.names.get("1.0", tk.END).strip()
        self.names.delete("1.0", tk.END)
        self.names.insert("1.0", (text + " " + name).strip())
        self._say(f"Added {name} to the requirement list.")

    def refresh_git(self) -> None:
        try:
            names = self._names()
            if not names:
                raise ValueError("Enter at least one package name to check.")
        except ValueError as exc:
            messagebox.showerror("Check git", str(exc))
            return
        root = Path(self.git_var.get())
        self.git_root = root
        self._work(
            "Checking whether those packages are on git…",
            lambda: check_packages_on_git(root, names),
            self._show_git_check,
        )

    def _show_git_check(self, report: dict | None) -> None:
        if not report:
            return
        self._fill_git(report.get("inventory") or [])
        tree = self.dep_tree
        tree.delete(*tree.get_children())
        on_git = report.get("on_git") or []
        missing = report.get("not_on_git") or []
        ok = tree.insert(
            "",
            tk.END,
            text=f"On git ({len(on_git)})",
            values=("on git", "", "yes", "spec + SOURCES in the git tree"),
            open=True,
        )
        miss = tree.insert(
            "",
            tk.END,
            text=f"Not on git ({len(missing)})",
            values=("missing", "", "no", "not in the git tree — fetch"),
            open=True,
        )
        for row in report.get("rows") or []:
            parent = ok if row.get("on_git") else miss
            tree.insert(
                parent,
                tk.END,
                text=row["name"],
                values=(
                    row.get("status") or "",
                    row.get("version") or "",
                    "yes" if row.get("on_git") else "no",
                    f"{row.get('folder') or row['name']}  SOURCES={row.get('sources') or 'no'}",
                ),
            )
        if not on_git:
            tree.insert(ok, tk.END, text="(none)", values=("", "", "", ""))
        if not missing:
            tree.insert(miss, tk.END, text="(none)", values=("", "", "", ""))
        self.tabs.select(0)
        for row in report.get("rows") or []:
            self._say(f"{row['name']}: {row['status']}")
        if missing:
            self._say(
                "Not on git: "
                + ", ".join(missing)
                + ". Click 3. Fetch missing onto git to pull public src.rpm."
            )
        else:
            self._say("All named packages are on git.")

    def refresh_projects(self) -> None:
        self._work(
            f"Listing projects under {self.output_root}…",
            lambda: list_projects(self.output_root),
            self._fill_projects,
        )

    def _fill_projects(self, projects: list[dict] | None, *, announce: bool = True) -> None:
        projects = projects or []
        self._listed_projects = projects
        grouped = group_projects(projects)
        cve_by_path: dict[str, str] = {}
        report = self._security_report or {}
        if report.get("scope") == "projects":
            for proj in report.get("projects") or []:
                open_n = int(proj.get("open_count") or 0)
                upd_n = int(proj.get("update_count") or 0)
                if open_n or upd_n:
                    cve_by_path[proj.get("path") or ""] = f"{open_n} open, {upd_n} updates"
                else:
                    cve_by_path[proj.get("path") or ""] = "no new CVEs"
        rows = []
        for _name, variants in grouped.items():
            for item in variants:
                rows.append(
                    (
                        item["name"],
                        item["arch"],
                        item["version"],
                        cve_by_path.get(item["path"], "scan to check"),
                        item["kernel"],
                        item["path"],
                    )
                )
        self._fill(self.proj_tree, rows)
        extra = ""
        for name, variants in grouped.items():
            arches = {v["arch"] for v in variants}
            if len(variants) > 1 or len(arches) > 1:
                extra += f" {name} has {len(variants)} variant(s): " + ", ".join(
                    f"{v['arch']}" for v in variants
                )
        if not announce:
            return
        if extra:
            self._say("Projects loaded." + extra)
        else:
            self._say(f"Projects under {self.output_root}: {len(projects)}")

    def _show_dep_hint(self) -> None:
        self.dep_tree.delete(*self.dep_tree.get_children())
        self.dep_tree.insert(
            "",
            tk.END,
            text="Click 2. Show dependencies",
            values=("", "", "", "uses the names in the box above (acl is already there)"),
        )

    def plan(self) -> None:
        try:
            names = self._names()
            if not names:
                raise ValueError("Enter at least one package name.")
        except ValueError as exc:
            messagebox.showerror("Requirement", str(exc))
            return
        root = Path(self.git_var.get())

        def job() -> dict:
            return plan_requirement(root, names)

        self._work(
            "Computing runtime / build-time tree…",
            job,
            self._show_plan,
        )

    def _git_cell(self, node: dict) -> str:
        if node.get("need") == "skipped":
            return "n/a"
        return "yes" if node.get("on_git") else "no"

    def _insert_dep_nodes(self, parent: str, nodes: list[dict], *, depth: int = 0) -> None:
        extra = 0
        shown = nodes
        if len(nodes) > 40:
            shown = nodes[:40]
            extra = len(nodes) - 40
        for node in shown:
            kids = node.get("children") or []
            iid = self.dep_tree.insert(
                parent,
                tk.END,
                text=node["name"],
                values=(
                    node.get("need") or "",
                    node.get("version") or "",
                    self._git_cell(node),
                    node.get("relation") or "",
                ),
                open=depth < 1 and node.get("need") != "skipped",
            )
            self._insert_dep_nodes(iid, kids, depth=depth + 1)
        if extra:
            self.dep_tree.insert(
                parent, tk.END, text=f"… {extra} more", values=("", "", "", "truncated")
            )

    def _show_plan(self, data: dict | None) -> None:
        if not data:
            return
        tree = self.dep_tree
        tree.delete(*tree.get_children())
        outline = data.get("tree") or {}
        runtime = outline.get("runtime") or []
        build = outline.get("build") or []
        skipped = outline.get("skipped") or []
        rt = tree.insert(
            "",
            tk.END,
            text="Runtime — on the image (spec Requires)",
            values=("runtime", "", "", "IMAGE_INSTALL / Requires"),
            open=True,
        )
        self._insert_dep_nodes(rt, runtime)
        bt = tree.insert(
            "",
            tk.END,
            text="Build-time — compile only (spec BuildRequires)",
            values=("build", "", "", "BuildRequires of the spec above"),
            open=True,
        )
        self._insert_dep_nodes(bt, build)
        sk = tree.insert(
            "",
            tk.END,
            text=f"Skipped ({len(skipped)}) — OE factory / host toolchain",
            values=("skipped", "", "", "not fetched onto git"),
            open=False,
        )
        self._insert_dep_nodes(sk, skipped[:40], depth=2)
        if len(skipped) > 40:
            tree.insert(sk, tk.END, text=f"… {len(skipped) - 40} more", values=("skipped", "", "", ""))
        missing = data.get("missing") or []
        if missing:
            miss = tree.insert(
                "",
                tk.END,
                text=f"Missing on git ({len(missing)}) — fetch from public SRPM",
                values=("missing", "", "no", "not in spec+SOURCES yet"),
                open=True,
            )
            for name in missing[:40]:
                tree.insert(miss, tk.END, text=name, values=("missing", "", "no", "fetch"))
            if len(missing) > 40:
                tree.insert(miss, tk.END, text=f"… {len(missing) - 40} more", values=("missing", "", "", ""))
        self.tabs.select(0)
        if missing:
            self._say(
                ", ".join(missing[:8])
                + " not on git — no Requires/BuildRequires to show yet. "
                "Click 3. Fetch missing, wait for it to finish, then 2. Show dependencies again."
            )
        else:
            self._say(
                "Plan: "
                f"{len(data.get('runtime') or [])} runtime, "
                f"{len(data.get('build') or [])} build-time, "
                f"{len(data.get('skipped') or [])} skipped."
            )

    def scan_project_security(self) -> None:
        git_root = Path(self.git_var.get())
        output = self.output_root
        self._work(
            "Checking open CVEs for packages in each generated project’s build…",
            lambda: security_report_for_projects(git_root, output, check_open=True),
            self._show_security,
        )

    def scan_security(self) -> None:
        names = self._names()
        if not names:
            messagebox.showerror("Security", "Enter at least one package name, or use Scan generated projects.")
            return
        root = Path(self.git_var.get())
        self._work(
            "Checking public mirrors for newer CVE-fix src.rpm and OSV for open CVEs…",
            lambda: security_report(root, names, check_open=True, query_osv=True),
            self._show_security,
        )

    def scan_security_all(self) -> None:
        root = Path(self.git_var.get())
        self._work(
            "Checking the whole git tree against public src.rpm (CVE fixes)…",
            lambda: security_report(root, None, check_open=True, query_osv=False),
            self._show_security,
        )

    def _show_security(self, report: dict | None) -> None:
        if not report:
            return
        self._security_report = report
        tree = self.sec_tree
        tree.delete(*tree.get_children())
        projects = report.get("projects") or []
        if report.get("scope") == "projects" or projects:
            if not projects:
                tree.insert(
                    "",
                    tk.END,
                    text="No generated projects",
                    values=("", "", "generate a project first", str(self.output_root)),
                )
            for proj in projects:
                open_n = int(proj.get("open_count") or 0)
                upd_n = int(proj.get("update_count") or 0)
                pkg_n = len(proj.get("packages") or [])
                if open_n or upd_n:
                    summary = f"{open_n} open CVE(s), {upd_n} newer src.rpm"
                else:
                    summary = f"no new CVEs ({pkg_n} packages in this build)"
                iid = tree.insert(
                    "",
                    tk.END,
                    text=f"{proj.get('name') or 'project'} ({proj.get('arch') or ''})",
                    values=("", "", summary, proj.get("path") or ""),
                    open=True,
                )
                rows = proj.get("rows") or []
                if not rows:
                    tree.insert(
                        iid,
                        tk.END,
                        text="(none)",
                        values=("", "", "no new CVEs", f"{pkg_n} packages in this build"),
                    )
                for row in rows:
                    tree.insert(
                        iid,
                        tk.END,
                        text=row.get("package") or "",
                        values=(
                            row.get("version") or "",
                            row.get("cve") or "",
                            row.get("status") or "",
                            row.get("where") or "",
                        ),
                    )
        else:
            for row in report.get("rows") or []:
                tree.insert(
                    "",
                    tk.END,
                    text=row.get("package") or "",
                    values=(
                        row.get("version") or "",
                        row.get("cve") or "",
                        row.get("status") or "",
                        row.get("where") or "",
                    ),
                )
        self.tabs.select(1)
        if report.get("scope") == "projects" and self._listed_projects:
            self._fill_projects(self._listed_projects, announce=False)
        if report.get("osv_error"):
            self._say("Public CVE lookup failed: " + str(report["osv_error"]))
        if report.get("scope") == "projects" and not projects:
            self._say("No generated projects under the output folder. Generate recipes first.")
            return
        open_n = int(report.get("open_count") or 0)
        upd_n = int(report.get("update_count") or 0)
        pkgs = ", ".join(report.get("updatable") or [])
        if open_n or upd_n:
            self._say(
                f"{open_n} open CVE(s), {upd_n} newer public src.rpm(s) with CVE fixes"
                + (f" for {pkgs}." if pkgs else ".")
                + " Review the Security fixes tab, then Pull updated packages."
            )
            return
        if report.get("scope") == "projects":
            self._say(
                f"No new CVEs in generated projects. Checked {len(report.get('packages') or [])} package(s) in those builds."
            )
            return
        if not (report.get("rows") or []):
            self._say("No CVE IDs on git and no newer public src.rpm for those packages.")
            return
        self._say(
            f"No new CVE updates. On git: {report.get('cve_count', 0)} CVE IDs already recorded, "
            f"{report.get('patched_count', 0)} with a patch file."
        )

    def approve_security_updates(self) -> None:
        report = self._security_report or {}
        names = list(report.get("updatable") or [])
        if not names:
            messagebox.showinfo(
                "Security",
                "Nothing to pull. Scan first. Rows with status “open” or “new CVE update” can be pulled.",
            )
            return
        details = [
            f"{r['package']}: {r['cve']}"
            for r in report.get("rows") or []
            if r.get("status") in {"open", "new CVE update"}
        ]
        ok = messagebox.askyesno(
            "Pull CVE-fix packages",
            "Download the latest public CentOS Stream / EPEL / Fedora src.rpm and replace spec+SOURCES on git for:\n\n"
            + ", ".join(names)
            + "\n\n"
            + "\n".join(details[:24])
            + ("\n…" if len(details) > 24 else "")
            + "\n\nThis overwrites those package folders.",
        )
        if not ok:
            self._say("Security update cancelled.")
            return
        root = Path(self.git_var.get())

        def after(results: list[dict] | None) -> None:
            for item in results or []:
                self._say(f"  {item['name']}: {item['result']}")
            self._fill_git(package_inventory(root))
            self._work(
                "Re-scanning after update…",
                lambda: security_report(root, tuple(names), check_open=True),
                self._show_security,
            )

        self._work(
            "Fetching approved public src.rpm onto git…",
            lambda: apply_approved_updates(root, names),
            after,
        )

    def fetch(self) -> None:
        if self._busy:
            return
        names = self._names()
        if not names:
            messagebox.showerror("Requirement", "Enter at least one package name.")
            return
        self._work(
            "Fetching missing public CentOS/EPEL/Fedora src.rpm onto git…",
            lambda: fulfill_requirement(Path(self.git_var.get()), names, fetch=True),
            self._fetch_done,
        )

    def _fetch_done(self, data: dict | None) -> None:
        if not data:
            return
        self._show_plan(data)
        for item in data.get("fetched") or []:
            self._say(f"  {item['name']}: {item['result']}")
        self._say(f"Wrote {data.get('closure_path')}")

    def create(self) -> None:
        if self._busy:
            return
        names = self._names()
        dest = Path(self.out_var.get())
        arch = self.arch_var.get()
        image = self.image_var.get().strip() or "rocket-linux"
        self._work(
            f"Generating Yocto project {dest} arch={arch}…",
            lambda: self._create_job(names, dest, arch, image),
            self._create_done,
        )

    def _create_job(self, names: tuple[str, ...], dest: Path, arch: str, image: str) -> dict:
        fulfill_requirement(Path(self.git_var.get()), names, fetch=False)
        owned = tuple(n for n in names if n in {"acl", "attr"})
        return create_project(
            Path(self.git_var.get()),
            dest,
            arch=arch,
            image_name=image,
            poky_path=self.poky_path,
            owned=owned,
        )

    def _create_done(self, info: dict | None) -> None:
        if not info:
            return
        self._fill_git(package_inventory(Path(self.git_var.get())))
        self._fill_projects(list_projects(self.output_root))
        self._say(
            f"Wrote {info['path']}  arch={info['arch']} machine={info['machine']}\n"
            "Copy that folder to the Linux VM and run build-kirkstone.sh. "
            "BitBake does not run on Windows."
        )
        messagebox.showinfo("Project", f"Wrote {info['path']}\nArch {info['arch']}")


if __name__ == "__main__":
    main()
