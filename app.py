
import tkinter as tk
import ui


class BHbilingSys(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("BHbiling Sys | Boarding house billing")
        self.geometry("1280x800")
        self.minsize(1020, 680)
        self.configure(bg=ui.BG)
        self.option_add("*Font", ("Segoe UI", 10))

        ui.apply_styles(self)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.workspace = ui.MainWorkspace(self, self)
        self.workspace.grid(row=0, column=0, sticky="nsew")

        self.bind("<Control-f>", self.workspace.focus_search)
        self.bind("<Control-n>", lambda _: self.workspace.open_form())

    def destroy(self):
        if hasattr(self, "workspace"):
            self.workspace.cleanup()
        super().destroy()


if __name__ == "__main__":
    BHbilingSys().mainloop()