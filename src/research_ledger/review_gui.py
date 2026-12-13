"""Operator-only desktop review. No socket, browser bridge, or MCP tool."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .db import ResearchLedger
from .project import sync_append_only_projections


def run_gui(ledger: ResearchLedger, approver: str) -> None:
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk
    from tkinter.scrolledtext import ScrolledText

    win = tk.Tk()
    win.title("决策审阅 · " + ledger.root.name)
    win.geometry("830x680")
    win.minsize(590, 490)
    win.configure(bg="#f5f6f8")
    win.option_add("*Font", "{Microsoft YaHei UI} 10")
    ink, muted, bg = "#202734", "#566375", "#f5f6f8"
    frame = tk.Frame(win, bg=bg, padx=22, pady=18)
    frame.pack(fill="both", expand=True)
    top = tk.Frame(frame, bg=bg)
    top.pack(fill="x")
    tk.Label(top, text="决策审阅", bg=bg, fg=ink, font=("Microsoft YaHei UI", 16, "bold")).pack(side="left")
    tk.Label(frame, text=str(ledger.root), bg=bg, fg=muted, anchor="w", wraplength=750,
             justify="left").pack(fill="x", pady=(4, 14))
    picker = ttk.Combobox(frame, state="readonly")
    picker.pack(fill="x", ipady=4)
    meta = tk.Label(frame, bg=bg, fg=muted, anchor="w", justify="left", wraplength=730)
    meta.pack(fill="x", pady=10)
    actions = tk.Frame(frame, bg=bg)
    actions.pack(side="bottom", fill="x", pady=(12, 0))
    notice = tk.Label(frame, text="核对变更后再操作。关闭窗口不会处理待审决策。", bg=bg, fg=muted,
                      anchor="w", justify="left", wraplength=720)
    notice.pack(fill="x", side="bottom", pady=(8, 0))
    box = ScrolledText(frame, wrap="word", relief="flat", padx=16, pady=14, bg="white", fg=ink,
                       font=("Microsoft YaHei UI", 11), spacing3=5, undo=True, height=10)
    box.pack(fill="both", expand=True)
    rows: list[dict[str, Any]] = []
    current = None
    editing = False

    def show():
        nonlocal current, editing
        editing = False
        current = rows[picker.current()] if rows and picker.current() >= 0 else None
        picker.configure(state="readonly" if rows else "disabled")
        box.configure(state="normal")
        box.delete("1.0", "end")
        for b in buttons:
            b.configure(state="normal" if current else "disabled")
        edit.configure(text="编辑")
        approve.configure(text="批准生效")
        if current:
            p = current
            status = "待审" if p["status"] == "pending" else "暂缓"
            meta.configure(text=f"{status}    ·    {p['event_type']}    ·    {p['grant_scope']}    ·    v{p['proposal_revision']}\n"
                           f"{p['proposal_id']}    ·    SHA-256  {p['content_sha256'][:16]}    ·    基准序号 {p['base_ledger_seq']}")
            box.insert("end", json.dumps(p["payload"], indent=2, ensure_ascii=False))
        else:
            meta.configure(text="当前没有待审决策")
        box.edit_reset()
        box.configure(state="disabled")

    def refresh():
        if editing and not messagebox.askyesno("刷新", "放弃未保存的编辑？", parent=win, default="no"):
            return
        rows[:] = ledger.list_proposals()
        picker.configure(values=[f"{i+1}/{len(rows)}    {p['title']}" for i, p in enumerate(rows)])
        if rows:
            picker.current(0)
        else:
            picker.set("")
        show()

    def toggle():
        nonlocal editing
        if editing:
            show()
            return
        editing = True
        picker.configure(state="disabled")
        for b in (defer, dismiss):
            b.configure(state="disabled")
        edit.configure(text="取消编辑")
        approve.configure(text="批准修改")
        box.configure(state="normal")
        box.focus_set()

    def decide(action):
        nonlocal editing
        if not current:
            return
        p = current
        payload = None
        reason = ""
        if editing:
            try:
                payload = json.loads(box.get("1.0", "end-1c"))
                if not isinstance(payload, dict):
                    raise ValueError("需要 JSON 对象")
            except ValueError as exc:
                messagebox.showerror("请检查变更内容", str(exc), parent=win)
                return
        if action == "丢弃":
            reason = simpledialog.askstring("丢弃决策", "请填写丢弃原因", parent=win)
            if not reason or not reason.strip():
                return
        label = "批准编辑后的内容" if editing else action
        prompt = f"{ledger.root.name}\n{p['title']}  ·  v{p['proposal_revision']}\n\n确认{label}？"
        if not messagebox.askyesno("确认决策", prompt, default="no", parent=win):
            return
        args = dict(proposal_id=p["proposal_id"], expected_content_sha256=p["content_sha256"],
                    role="human_approver")
        try:
            if action == "批准":
                result = ledger.approve_proposal(**args, approver_id=approver, verification_source="local_gui",
                                                 edited_payload=payload)
                if result.get("status") == "already_approved":
                    label = "已由其他人批准"
            elif action == "暂缓":
                ledger.defer_proposal(**args)
            elif action == "丢弃":
                ledger.dismiss_proposal(**args, reason=reason.strip())
        except Exception as exc:
            messagebox.showerror("操作未完成，请核对最新版本", str(exc), parent=win)
            return
        editing = False
        notice.configure(text=f"{label}  ·  {p['title']}", fg="#08734f")
        refresh()
        if action == "批准":
            try:
                sync_append_only_projections(ledger)
            except Exception as exc:
                messagebox.showwarning("已批准，账本文件同步失败", str(exc), parent=win)

    def button(text, callback, primary=False, danger=False):
        btn = tk.Button(actions, text=text, command=callback, relief="flat", padx=15, pady=6,
                        fg="white" if primary else ("#b52e30" if danger else ink),
                        bg=ink if primary else "#e5e9f0", cursor="hand2")
        btn.pack(side="left", padx=(0, 9))
        return btn

    approve = button("批准生效", lambda: decide("批准"), primary=True)
    edit = button("编辑", toggle)
    defer = button("暂缓", lambda: decide("暂缓"))
    dismiss = button("丢弃", lambda: decide("丢弃"), danger=True)
    buttons = (approve, edit, defer, dismiss)
    ttk.Button(top, text="刷新", command=refresh).pack(side="right")
    picker.bind("<<ComboboxSelected>>", lambda _: show())
    win.protocol("WM_DELETE_WINDOW", lambda: win.destroy() if not editing or messagebox.askyesno(
        "关闭", "放弃未保存的编辑？", default="no", parent=win) else None)
    refresh()
    win.mainloop()


if __name__ == "__main__":
    import argparse
    import getpass
    from tkinter import messagebox

    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    try:
        run_gui(ResearchLedger(args.root), getpass.getuser())
    except Exception as exc:
        messagebox.showerror("无法打开决策审阅", str(exc))
