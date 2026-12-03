import csv
import queue
import threading
import tkinter as tk
from datetime import date, datetime
from tkinter import filedialog, messagebox, simpledialog, ttk

import storage

BG = "#faf8f0"
INK = "#3b382e"
MUTED = "#7e866d"
TEAL = "#6f8653"
NAVY = "#738956"
WHITE = "#f4f6ea"
LINE = "#aeb89a"

LABELS = {"bills": "Billing", "boarders": "Boarders", "rooms": "Rooms"}
SINGULAR = {"bills": "bill", "boarders": "boarder", "rooms": "room"}
BOARDER_STATUSES = ("Active", "Moved Out", "On leave")
COLUMNS = {
    "bills": (
        ("id", "ID", 60),
        ("boarder_name", "BOARDER", 180),
        ("room_label", "ROOM", 100),
        ("billing_month", "MONTH", 115),
        ("total_display", "TOTAL DUE", 125),
        ("paid_display", "PAID", 120),
        ("balance_display", "BALANCE", 120),
        ("status", "STATUS", 105),
    ),
    "boarders": (
        ("id", "ID", 60),
        ("name", "BOARDER NAME", 200),
        ("contact", "CONTACT", 150),
        ("room_label", "ROOM", 120),
        ("move_in_date", "MOVE-IN", 125),
        ("status", "STATUS", 115),
    ),
    "rooms": (
        ("id", "ID", 60),
        ("room_number", "ROOM NO.", 130),
        ("capacity", "CAPACITY", 110),
        ("occupied", "OCCUPIED", 110),
        ("availability", "AVAILABILITY", 130),
        ("rate_display", "MONTHLY RATE", 150),
    ),
}


def make_label(parent, text, size=10, color=INK, bg=BG, bold=False, **kwargs):
    return tk.Label(
        parent,
        text=text,
        font=("Segoe UI Semibold" if bold else "Segoe UI", size),
        fg=color,
        bg=bg,
        **kwargs,
    )


def apply_styles(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(
        "TButton",
        font=("Segoe UI", 10),
        padding=(14, 9),
        background=WHITE,
        foreground=INK,
        bordercolor=LINE,
        focusthickness=2,
        focuscolor=TEAL,
    )
    style.map(
        "TButton",
        background=[("active", "#e7ecd8")],
        foreground=[("disabled", "#9ea590")],
    )
    style.configure("Primary.TButton", background=TEAL, foreground=WHITE, bordercolor=TEAL)
    style.map(
        "Primary.TButton",
        background=[("active", "#5b7042"), ("disabled", "#aebd9b")],
        foreground=[("disabled", WHITE)],
    )
    style.configure("Danger.TButton", foreground="#a63a3a")
    style.configure("TEntry", padding=10, fieldbackground=WHITE, bordercolor=LINE)
    style.configure("TCombobox", padding=9, fieldbackground=WHITE, bordercolor=LINE)
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", WHITE)],
        selectbackground=[("readonly", WHITE)],
        selectforeground=[("readonly", INK)],
    )
    style.configure(
        "Treeview",
        background=WHITE,
        fieldbackground=WHITE,
        foreground=INK,
        rowheight=50,
        borderwidth=0,
        font=("Segoe UI", 10),
    )
    style.configure(
        "Treeview.Heading",
        background="#f7f9f2",
        foreground=MUTED,
        padding=(12, 13),
        font=("Segoe UI Semibold", 9),
        relief="flat",
    )
    style.map("Treeview", background=[("selected", "#dfe7cd")], foreground=[("selected", INK)])
    style.map("Treeview.Heading", background=[("active", "#edf1e4")])


class MainWorkspace(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        self.app = app
        self.data = {k: [] for k in LABELS}
        self.entity = "bills"
        self.ready = False
        self.busy = False
        self.events = queue.Queue()
        self.search = tk.StringVar()
        self.filter = tk.StringVar(value="All statuses")
        self.status = tk.StringVar(value="Connecting to MySQL…")

        self._layout()
        self.search.trace_add("write", lambda *_: self.render())
        self._poll_job = self.after(80, self.poll)
        self._initial_job = self.after(150, self.refresh)

    def cleanup(self):
        for job in (self._poll_job, self._initial_job):
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
        self._poll_job = None
        self._initial_job = None

    def _layout(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = tk.Frame(self, bg=NAVY, width=215)
        sidebar.grid(row=0, column=0, sticky="ns")
        sidebar.pack_propagate(False)

        brand = tk.Frame(sidebar, bg=NAVY)
        brand.pack(fill="x", padx=23, pady=(32, 0))
        make_label(brand, "B", 21, WHITE, "#869c67", True, width=2).pack(side="left")
        make_label(brand, " BHbiling Sys", 16, WHITE, NAVY, True).pack(side="left")
        make_label(sidebar, "BILLING WORKSPACE", 8, "#c2cea9", NAVY, True).pack(anchor="w", padx=25, pady=(13, 42))
        make_label(sidebar, "MANAGE", 8, "#c2cea9", NAVY, True).pack(anchor="w", padx=25, pady=(0, 12))

        self.nav = {}
        for key, title in LABELS.items():
            btn = tk.Button(
                sidebar,
                text=f"  {title}",
                anchor="w",
                padx=18,
                pady=14,
                font=("Segoe UI Semibold", 11),
                relief="flat",
                bd=0,
                cursor="hand2",
                command=lambda entity=key: self.navigate(entity),
                activebackground="#617546",
                activeforeground=WHITE,
            )
            btn.pack(fill="x", padx=13, pady=3)
            self.nav[key] = btn

        footer = tk.Frame(sidebar, bg=NAVY)
        footer.pack(side="bottom", fill="x", padx=24, pady=27)
        make_label(footer, "BOARDING HOUSE OPS", 8, "#c2cea9", NAVY, True).pack(anchor="w")
        make_label(footer, "Rooms. Boarders. Monthly Dues.", 9, "#dbe3ca", NAVY).pack(anchor="w", pady=(7, 0))

        main = tk.Frame(self, bg=BG)
        main.grid(row=0, column=1, sticky="nsew", padx=32, pady=(25, 18))
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(5, weight=1)

        topline = tk.Frame(main, bg=BG)
        topline.grid(row=0, column=0, sticky="ew", pady=(0, 22))
        make_label(topline, "WORKSPACE  /  BHBILING SYS", 9, MUTED, bold=True).pack(side="left")
        self.connection_label = make_label(topline, "●  Connecting", 9, TEAL)
        self.connection_label.pack(side="right")

        heading = tk.Frame(main, bg=BG)
        heading.grid(row=1, column=0, sticky="ew")
        copy = tk.Frame(heading, bg=BG)
        copy.pack(side="left")
        self.title_label = make_label(copy, "Billing", 28, bold=True)
        self.title_label.pack(anchor="w")
        self.subtitle = make_label(copy, "Track monthly rent, utility charges, and payment balances.", 10, MUTED)
        self.subtitle.pack(anchor="w", pady=(5, 0))
        self.add_button = ttk.Button(heading, text="+  Add bill", style="Primary.TButton", command=self.open_form)
        self.add_button.pack(side="right", anchor="center")

        cards = tk.Frame(main, bg=BG)
        cards.grid(row=2, column=0, sticky="ew", pady=22)
        card_defs = [
            ("collected", "COLLECTED PAYMENTS", TEAL),
            ("unpaid", "OUTSTANDING BALANCE", INK),
            ("boarders", "ACTIVE BOARDERS", INK),
            ("rooms", "AVAILABLE ROOMS", INK),
        ]
        self.count_labels = {}
        for idx, (key, title, color) in enumerate(card_defs):
            cards.grid_columnconfigure(idx, weight=1, uniform="cards")
            card = tk.Frame(cards, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
            card.grid(row=0, column=idx, sticky="ew", padx=(0 if idx == 0 else 6, 0 if idx == 3 else 6))
            make_label(card, title, 8, MUTED, WHITE, True).pack(anchor="w", padx=16, pady=(15, 5))
            val = make_label(card, "—", 22, color, WHITE, True)
            val.pack(anchor="w", padx=16, pady=(0, 14))
            self.count_labels[key] = val

        tools = tk.Frame(main, bg=BG)
        tools.grid(row=3, column=0, sticky="ew", pady=(0, 14))
        tools.grid_columnconfigure(0, weight=1)
        self.search_entry = ttk.Entry(tools, textvariable=self.search)
        self.search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        self.filter_combo = ttk.Combobox(tools, textvariable=self.filter, state="readonly", width=22)
        self.filter_combo.grid(row=0, column=1, padx=(0, 12))
        self.filter_combo.bind("<<ComboboxSelected>>", lambda _: self.render())
        self.refresh_button = ttk.Button(tools, text="↻  Refresh", command=self.refresh)
        self.refresh_button.grid(row=0, column=2)

        self.search_hint = make_label(main, "Search by boarder, room, billing month, or status", 9, MUTED)
        self.search_hint.grid(row=4, column=0, sticky="w", pady=(0, 10))

        table_frame = tk.Frame(main, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
        table_frame.grid(row=5, column=0, sticky="nsew")
        table_frame.grid_columnconfigure(0, weight=1)
        table_frame.grid_rowconfigure(0, weight=1)

        self.table = ttk.Treeview(table_frame, show="headings", selectmode="browse")
        self.table.grid(row=0, column=0, sticky="nsew")
        yscroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll = ttk.Scrollbar(table_frame, orient="horizontal", command=self.table.xview)
        xscroll.grid(row=1, column=0, sticky="ew")
        self.table.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.table.tag_configure("alternate", background="#fbfcf7")
        self.table.bind("<<TreeviewSelect>>", lambda _: self.update_actions())
        self.table.bind("<Double-1>", self.edit_from_table)
        self.table.bind("<Return>", lambda _: self.open_form(self.selected()))

        self.empty = tk.Frame(table_frame, bg=WHITE)
        self.empty_title = make_label(self.empty, "No records yet", 17, INK, WHITE, True)
        self.empty_title.pack(pady=(0, 8))
        self.empty_copy = make_label(self.empty, "Add a record to get started.", 10, MUTED, WHITE, wraplength=420, justify="center")
        self.empty_copy.pack()

        bottom = tk.Frame(main, bg=BG)
        bottom.grid(row=6, column=0, sticky="ew", pady=(16, 0))
        self.result_label = make_label(bottom, "Loading records…", 9, MUTED)
        self.result_label.pack(side="left")

        self.delete_button = ttk.Button(bottom, text="Delete", style="Danger.TButton", command=self.delete_selected)
        self.delete_button.pack(side="right")
        self.edit_button = ttk.Button(bottom, text="Option", command=lambda: self.open_form(self.selected()))
        self.edit_button.pack(side="right", padx=8)
        self.pay_button = ttk.Button(bottom, text="Record payment", style="Primary.TButton", command=self.record_payment_dialog)
        self.pay_button.pack(side="right", padx=(0, 4))
        self.export_button = ttk.Button(bottom, text="Export CSV", command=self.export)
        self.export_button.pack(side="right", padx=(0, 8))

        self.status_label = tk.Label(
            main,
            textvariable=self.status,
            anchor="w",
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 9),
            wraplength=900,
            justify="left",
        )
        self.status_label.grid(row=7, column=0, sticky="ew", pady=(14, 0))
        self.navigate("bills")

    def focus_search(self, _=None):
        self.search_entry.focus_set()
        self.search_entry.selection_range(0, "end")
        return "break"

    def edit_from_table(self, event):
        if self.table.identify_region(event.x, event.y) == "cell":
            record = self.selected()
            if record:
                self.open_form(record)

    def navigate(self, entity):
        self.table.selection_remove(*self.table.selection())
        self.entity = entity
        self.search.set("")
        self.filter.set("")
        self.title_label.config(text=LABELS[entity])
        self.subtitle.config(text={
            "bills": "Track monthly rent, utility charges, and payment balances.",
            "boarders": "Manage tenants, room assignments, and active status.",
            "rooms": "Monitor room capacities, occupancy, and monthly rates.",
        }[entity])
        self.add_button.config(text=f"+  Add {SINGULAR[entity]}")
        self.search_hint.config(text={
            "bills": "Search by boarder, room, billing month, or status",
            "boarders": "Search by boarder name, contact, room, or status",
            "rooms": "Search by room number or availability",
        }[entity])
        self.pay_button.pack_forget()
        if entity == "bills":
            self.pay_button.pack(side="right", padx=(0, 4))
        for key, btn in self.nav.items():
            is_active = key == entity
            btn.config(
                bg="#637848" if is_active else NAVY,
                fg=WHITE if is_active else "#dce4cc",
            )
        self.configure_filters()
        self.render()

    def configure_filters(self):
        if self.entity == "bills":
            opts = ["All statuses", "Unpaid", "Partial", "Paid"]
        elif self.entity == "boarders":
            opts = ["All statuses", *BOARDER_STATUSES]
        else:
            opts = ["All rooms", "Available", "Full"]
        self.filter_combo.config(values=opts)
        if self.filter.get() not in opts:
            self.filter.set(opts[0])

    def visible_rows(self):
        q = self.search.get().strip().casefold()
        f = self.filter.get()
        rows = self.data[self.entity]
        result = []
        for r in rows:
            if self.entity == "bills" and f in ("Unpaid", "Partial", "Paid") and r.get("status") != f:
                continue
            if self.entity == "boarders" and f in BOARDER_STATUSES and r.get("status") != f:
                continue
            if self.entity == "rooms":
                if f == "Available" and int(r.get("occupied", 0)) >= int(r.get("capacity", 0)):
                    continue
                if f == "Full" and int(r.get("occupied", 0)) < int(r.get("capacity", 0)):
                    continue
            if q and q not in " ".join(str(v or "") for v in r.values()).casefold():
                continue
            result.append(r)
        return result

    def render(self):
        if not hasattr(self, "table"):
            return
        selected = self.table.selection()
        self.table.delete(*self.table.get_children())
        cols = COLUMNS[self.entity]
        self.table.config(columns=[c[0] for c in cols])
        for key, title, width in cols:
            self.table.heading(key, text=title, anchor="w")
            self.table.column(key, width=width, minwidth=60 if key == "id" else 95, stretch=key != "id", anchor="w")
        rows = self.visible_rows()
        for idx, row in enumerate(rows):
            vals = [row.get(key) if row.get(key) is not None else "Unassigned" for key, _, _ in cols]
            self.table.insert("", "end", iid=str(row["id"]), values=vals, tags=("alternate",) if idx % 2 else ())
        if selected and self.table.exists(selected[0]):
            self.table.selection_set(selected[0])
        self.result_label.config(text=f"{len(rows)} of {len(self.data[self.entity])} {self.entity}")
        if rows:
            self.empty.place_forget()
        else:
            title = "Waiting for MySQL" if not self.ready else ("No matching records" if self.data[self.entity] else f"No {self.entity} yet")
            copy = "Connect to MySQL to load records." if not self.ready else (
                "Try another search or filter." if self.data[self.entity] else f"Click + Add {SINGULAR[self.entity]} to create one."
            )
            self.empty_title.config(text=title)
            self.empty_copy.config(text=copy)
            self.empty.place(relx=0.5, rely=0.5, anchor="center")
        self.update_actions()

    def selected(self):
        sel = self.table.selection()
        return next((r for r in self.data[self.entity] if sel and str(r["id"]) == sel[0]), None)

    def update_actions(self):
        state = "normal" if self.ready and not self.busy else "disabled"
        self.add_button.config(state=state)
        has_sel = bool(self.selected())
        self.edit_button.config(state=state if has_sel else "disabled")
        self.delete_button.config(state=state if has_sel else "disabled")
        self.pay_button.config(state=state if (has_sel and self.entity == "bills") else "disabled")
        self.refresh_button.config(state="disabled" if self.busy else "normal")
        self.export_button.config(state=state if self.visible_rows() else "disabled")

    def background(self, operation, success, failure):
        self.busy = True
        self.update_actions()

        def run():
            try:
                res = operation()
                self.events.put((success, res))
            except Exception as err:
                self.events.put((failure, str(err)))

        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        if not self.winfo_exists():
            return
        try:
            cb, res = self.events.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            cb(res)
            self.update_actions()
        self._poll_job = self.after(80, self.poll)

    def refresh(self):
        if self.busy:
            return
        self.status.set("Loading BHbiling Sys records…")

        def load():
            if not self.ready:
                storage.initialize()
            return storage.snapshot()

        def loaded(data):
            self.data = data
            self.ready = True
            self.connection_label.config(text="●  MySQL connected", fg=TEAL)
            self.status_label.config(fg=MUTED)
            self.status.set(f"BHbiling Sys · Up to date {datetime.now():%I:%M %p}    |    Ctrl+F to search · Ctrl+N to add")

            collected = sum(b["amount_paid"] for b in data["bills"])
            unpaid = sum(b["balance_amount"] for b in data["bills"])
            active_boarders = sum(1 for b in data["boarders"] if b["status"] == "Active")
            open_rooms = sum(1 for r in data["rooms"] if r["occupied"] < r["capacity"])

            self.count_labels["collected"].config(text=f"₱{collected:,.0f}")
            self.count_labels["unpaid"].config(text=f"₱{unpaid:,.0f}")
            self.count_labels["boarders"].config(text=f"{active_boarders}")
            self.count_labels["rooms"].config(text=f"{open_rooms}/{len(data['rooms'])}")

            self.configure_filters()
            self.render()

        def failed(error):
            self.ready = False
            self.connection_label.config(text="●  Connection unavailable", fg="#a63a3a")
            self.status_label.config(fg="#a63a3a")
            self.status.set(error)
            self.render()

        self.background(load, loaded, failed)

    def open_form(self, record=None):
        if self.ready and not self.busy:
            RecordDialog(self, self.entity, record)

    def record_payment_dialog(self):
        row = self.selected()
        if not row or self.entity != "bills" or self.busy:
            return
        amt = simpledialog.askstring(
            "BHbiling Sys — Record Payment",
            f"Boarder: {row['boarder_name']} ({row['billing_month']})\nRemaining Balance: PHP {row['balance_amount']:,.2f}\n\nEnter payment amount:",
            parent=self,
        )
        if amt is None:
            return
        self.background(
            lambda: storage.record_payment(row["id"], amt),
            lambda _: self.refresh(),
            lambda err: messagebox.showerror("Payment Error", err, parent=self),
        )

    def delete_selected(self):
        row = self.selected()
        if not row or self.busy:
            return
        label = row.get("name") or row.get("room_number") or f"Bill #{row['id']}"
        msg = f"Delete {SINGULAR[self.entity]} “{label}”?\n\nThis cannot be undone."
        if messagebox.askyesno("Delete record", msg, parent=self, icon="warning", default="no"):
            self.background(
                lambda: storage.delete(self.entity, row["id"]),
                lambda _: self.refresh(),
                lambda err: messagebox.showerror("Delete Error", err, parent=self),
            )

    def export(self):
        rows = self.visible_rows()
        if not rows:
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export visible records",
            defaultextension=".csv",
            initialfile=f"bhbiling_{self.entity}.csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if not path:
            return
        try:
            cols = COLUMNS[self.entity]
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([label for _, label, _ in cols])
                writer.writerows([[row.get(key, "") for key, _, _ in cols] for row in rows])
            self.status.set(f"Exported {len(rows)} {self.entity} to {path}")
        except OSError as err:
            messagebox.showerror("Export Error", str(err), parent=self)


class RecordDialog(tk.Toplevel):
    def __init__(self, workspace, entity, record):
        super().__init__(workspace.app)
        self.workspace, self.entity, self.record = workspace, entity, record
        self.saving = False
        self.title(f"BHbiling Sys · {'Edit' if record else 'Add'} {SINGULAR[entity]}")
        self.configure(bg=WHITE)
        self.resizable(False, False)
        self.transient(workspace.app)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _: self.close())

        frame = tk.Frame(self, bg=WHITE, padx=28, pady=24)
        frame.pack(fill="both", expand=True)
        make_label(frame, f"{'Edit' if record else 'Add'} {SINGULAR[entity]}", 20, bg=WHITE, bold=True).pack(anchor="w")
        make_label(frame, "Keep room assignments, boarders, and monthly bills accurate.", 10, MUTED, WHITE).pack(anchor="w", pady=(4, 18))

        self.fields = {}
        self.options_map = {}

        if entity == "rooms":
            specs = [
                ("room_number", "Room number *", "entry", str(record.get("room_number", "")) if record else ""),
                ("capacity", "Bed capacity *", "entry", str(record.get("capacity", "2")) if record else "2"),
                ("monthly_rate", "Monthly rate (PHP) *", "entry", str(record.get("monthly_rate", "0.00")) if record else "0.00"),
            ]
        elif entity == "boarders":
            room_opts = {"Unassigned": None}
            for r in workspace.data["rooms"]:
                if r["occupied"] < r["capacity"] or (record and record.get("room_id") == r["id"]):
                    room_opts[f"Room {r['room_number']} ({r['rate_display']})"] = r["id"]
            self.options_map["room_id"] = room_opts
            cur_room = next((k for k, v in room_opts.items() if v == (record.get("room_id") if record else None)), "Unassigned")
            specs = [
                ("name", "Full name *", "entry", str(record.get("name", "")) if record else ""),
                ("contact", "Contact number *", "entry", str(record.get("contact", "")) if record else ""),
                ("room_id", "Assigned room", "combo", cur_room, list(room_opts.keys())),
                ("move_in_date", "Move-in date (YYYY-MM-DD) *", "entry", str(record.get("move_in_date", date.today().isoformat())) if record else date.today().isoformat()),
                ("status", "Status", "combo", str(record.get("status", "Active")) if record else "Active", list(BOARDER_STATUSES)),
            ]
        else:
            b_opts = {f"{b['name']} ({b['room_label'] or 'No room'})": b["id"] for b in workspace.data["boarders"] if b["status"] == "Active" or (record and record.get("boarder_id") == b["id"])}
            self.options_map["boarder_id"] = b_opts
            cur_b = next((k for k, v in b_opts.items() if v == (record.get("boarder_id") if record else None)), next(iter(b_opts), ""))
            specs = [
                ("boarder_id", "Boarder *", "combo", cur_b, list(b_opts.keys())),
                ("billing_month", "Billing month *", "entry", str(record.get("billing_month", date.today().strftime("%b %Y"))) if record else date.today().strftime("%b %Y")),
                ("electric_fee", "Electric fee (PHP)", "entry", str(record.get("electric_fee", "0.00")) if record else "0.00"),
                ("water_fee", "Water fee (PHP)", "entry", str(record.get("water_fee", "0.00")) if record else "0.00"),
                ("extra_fee", "Extra / appliance fee (PHP)", "entry", str(record.get("extra_fee", "0.00")) if record else "0.00"),
                ("amount_paid", "Amount paid (PHP)", "entry", str(record.get("amount_paid", "0.00")) if record else "0.00"),
            ]

        first = None
        for spec in specs:
            key, text, kind, initial = spec[0], spec[1], spec[2], spec[3]
            make_label(frame, text, 9, bg=WHITE, bold=True).pack(anchor="w", pady=(0, 5))
            var = tk.StringVar(value=initial)
            self.fields[key] = var
            if kind == "combo":
                widget = ttk.Combobox(frame, textvariable=var, values=spec[4], state="readonly", width=44)
            else:
                widget = ttk.Entry(frame, textvariable=var, width=46)
            widget.pack(fill="x", pady=(0, 13))
            first = first or widget

        self.error = make_label(frame, "", 9, "#a63a3a", WHITE, wraplength=390, justify="left")
        self.error.pack(anchor="w", pady=(2, 10))

        actions = tk.Frame(frame, bg=WHITE)
        actions.pack(fill="x")
        self.save_button = ttk.Button(
            actions,
            text="Save changes" if record else f"Add {SINGULAR[entity]}",
            style="Primary.TButton",
            command=self.save,
        )
        self.save_button.pack(side="right")
        self.cancel_button = ttk.Button(actions, text="Cancel", command=self.close)
        self.cancel_button.pack(side="right", padx=8)

        root = workspace.app
        self.update_idletasks()
        x = root.winfo_x() + (root.winfo_width() - self.winfo_width()) // 2
        y = root.winfo_y() + (root.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        if first:
            first.focus_set()

    def close(self):
        if not self.saving:
            self.destroy()

    def save(self):
        if self.saving:
            return
        raw = {}
        for k, var in self.fields.items():
            val = var.get()
            raw[k] = self.options_map[k].get(val) if k in self.options_map else val
        try:
            cleaned = storage.validate(self.entity, raw, self.record)
        except storage.StorageError as err:
            self.error.config(text=str(err))
            return

        self.saving = True
        self.save_button.config(state="disabled", text="Saving…")
        self.cancel_button.config(state="disabled")
        self.error.config(text="")

        def done(_):
            self.destroy()
            self.workspace.refresh()

        def fail(err):
            self.saving = False
            self.save_button.config(state="normal", text="Save changes" if self.record else f"Add {SINGULAR[self.entity]}")
            self.cancel_button.config(state="normal")
            self.error.config(text=err)

        self.workspace.background(
            lambda: storage.save(self.entity, cleaned, self.record["id"] if self.record else None),
            done,
            fail,
        )