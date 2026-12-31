"""部品表を CSV に書き出す小さな画面（tkinter）。使い方: python parts_export.py"""
import csv
import json
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

HERE = Path(__file__).resolve().parent


def load_settings():
    settings = json.loads((HERE / "settings.json").read_text(encoding="utf-8"))
    return {"out": settings["output_dir"], "last": settings["last_file"]}


def load_parts():
    return json.loads((HERE / "parts.json").read_text(encoding="utf-8"))


def export(parts, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["品番", "品名", "数量", "単価"])
        for p in parts:
            writer.writerow([p["code"], p["name"], p["qty"], p["price"]])


def write_csv(parts, path):
    lines = ["品番,品名,数量,単価"] + [f'{p["code"]},{p["name"]},{p["qty"]},{p["price"]}' for p in parts]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    settings = load_settings()
    root = tk.Tk()
    root.title("部品表の書き出し")
    parts = load_parts()
    box = tk.Listbox(root, width=40)
    for p in parts:
        box.insert("end", f'{p["code"]}  {p["name"]}  {p["qty"]}')
    box.pack(padx=12, pady=12)

    def on_export():
        path = HERE / settings["out"] / "parts.csv"
        path.parent.mkdir(exist_ok=True)
        write_csv(parts, path)
        messagebox.showinfo("書き出し", f"{path} に書き出しました")

    tk.Button(root, text="CSV に書き出す", command=on_export).pack(pady=(0, 12))
    root.mainloop()


if __name__ == "__main__":
    main()
