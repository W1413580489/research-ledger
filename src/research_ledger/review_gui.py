"""Operator-only desktop review & history grouping. No socket, browser bridge, or MCP tool."""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from .db import ResearchLedger
from .vocab import DEFAULT_VOCAB
from .group_directory import directory as group_directory
from .group_directory import scope as group_scope
from .group_directory import valid as valid_label
from .project import sync_append_only_projections
from .timeline_history import prepare as prepare_history_link
from .timeline_history import preview as preview_history


def _format_candidate_label(cand: dict[str, Any]) -> str:
    title = cand.get("display_title") or cand["scope"].get("config_version") or cand["scope"]["plan_id"]
    parts = [title]
    span = cand.get("date_span") or ""
    if span and span not in title:
        parts.append(span)
    parts.append(f"{cand['run_count']} 次运行")
    if cand.get("exception_runs", 0) > 0:
        parts.append(f"⚠ 异常 {cand['exception_runs']}")
    if cand.get("pending_runs", 0) > 0:
        parts.append(DEFAULT_VOCAB.display_label("timeline_handoff", "pending_verify") + f" {cand['pending_runs']}")
    return "  ·  ".join(parts)


def run_gui(ledger: ResearchLedger, approver: str) -> None:
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk
    from tkinter.scrolledtext import ScrolledText

    meta_snap = ledger.get_meta_snapshot()
    proj_name = meta_snap.get("project_name") or ledger.root.name

    win = tk.Tk()
    win.title("本地人工审阅 · " + proj_name)
    win.geometry("880x720")
    win.minsize(640, 540)
    win.configure(bg="#f5f6f8")
    win.option_add("*Font", "{Microsoft YaHei UI} 10")
    ink, muted, bg = "#202734", "#566375", "#f5f6f8"

    outer = tk.Frame(win, bg=bg, padx=20, pady=16)
    outer.pack(fill="both", expand=True)
    top = tk.Frame(outer, bg=bg)
    top.pack(fill="x")
    tk.Label(top, text="本地人工审阅 · " + proj_name, bg=bg, fg=ink,
             font=("Microsoft YaHei UI", 15, "bold")).pack(side="left")
    tk.Label(outer, text=str(ledger.root), bg=bg, fg=muted, anchor="w", wraplength=820,
             justify="left").pack(fill="x", pady=(3, 10))

    notebook = ttk.Notebook(outer)
    notebook.pack(fill="both", expand=True)

    # =========================================================================
    # TAB 1: PROPOSAL REVIEW (keep existing widget text & first tk.Text intact)
    # =========================================================================
    frame = tk.Frame(notebook, bg=bg, padx=14, pady=12)
    notebook.add(frame, text="决策审阅")

    picker = ttk.Combobox(frame, state="readonly")
    picker.pack(fill="x", ipady=4)
    meta = tk.Label(frame, bg=bg, fg=muted, anchor="w", justify="left", wraplength=780)
    meta.pack(fill="x", pady=10)
    actions = tk.Frame(frame, bg=bg)
    actions.pack(side="bottom", fill="x", pady=(12, 0))
    notice = tk.Label(frame, text="核对变更后再操作。关闭窗口不会处理待审决策。", bg=bg, fg=muted,
                      anchor="w", justify="left", wraplength=780)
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

    def refresh_proposals():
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
        prompt = f"{proj_name}\n{p['title']}  ·  v{p['proposal_revision']}\n\n确认{label}？"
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
        refresh_proposals()
        if action == "批准":
            try:
                sync_append_only_projections(ledger)
            except Exception as exc:
                messagebox.showwarning("已批准，账本文件同步失败", str(exc), parent=win)

    def button(parent, text, callback, primary=False, danger=False):
        btn = tk.Button(parent, text=text, command=callback, relief="flat", padx=15, pady=6,
                        fg="white" if primary else ("#b52e30" if danger else ink),
                        bg=ink if primary else "#e5e9f0", cursor="hand2")
        btn.pack(side="left", padx=(0, 9))
        return btn

    approve = button(actions, "批准生效", lambda: decide("批准"), primary=True)
    edit = button(actions, "编辑", toggle)
    defer = button(actions, "暂缓", lambda: decide("暂缓"))
    dismiss = button(actions, "丢弃", lambda: decide("丢弃"), danger=True)
    buttons = (approve, edit, defer, dismiss)
    picker.bind("<<ComboboxSelected>>", lambda _: show())

    # =========================================================================
    # TAB 2: HISTORY GROUPING (local human-only confirm & undo)
    # =========================================================================
    hframe = tk.Frame(notebook, bg=bg, padx=14, pady=12)
    notebook.add(hframe, text="历史分组整理")

    h_state: dict[str, Any] = {
        "preview": None,
        "events": [],
        "filtered": [],
        "current": None,
        "check_vars": [],
        "tasks": [],
        "groups_by_task": {},
        "active_links": [],
    }

    h_filter_bar = tk.Frame(hframe, bg=bg)
    h_filter_bar.pack(fill="x", pady=(0, 8))
    tk.Label(h_filter_bar, text="筛选：", bg=bg, fg=muted).pack(side="left")
    h_search_var = tk.StringVar()
    h_search = tk.Entry(h_filter_bar, textvariable=h_search_var, relief="solid", bd=1, bg="white", fg=ink)
    h_search.pack(side="left", fill="x", expand=True, padx=(4, 10), ipady=2)
    h_only_exc = tk.BooleanVar(value=False)
    tk.Checkbutton(h_filter_bar, text="仅看含异常", variable=h_only_exc, bg=bg, fg=ink,
                   activebackground=bg, command=lambda: apply_history_filter()).pack(side="left")

    h_picker = ttk.Combobox(hframe, state="readonly")
    h_picker.pack(fill="x", ipady=4)
    h_meta = tk.Label(hframe, bg=bg, fg=muted, anchor="w", justify="left", wraplength=780)
    h_meta.pack(fill="x", pady=(8, 6))

    # Scrollable checklist of member runs
    h_runs_outer = tk.Frame(hframe, bg="white", bd=1, relief="solid")
    h_runs_outer.pack(fill="both", expand=True, pady=(0, 8))
    h_canvas = tk.Canvas(h_runs_outer, bg="white", highlightthickness=0, height=150)
    h_scroll = ttk.Scrollbar(h_runs_outer, orient="vertical", command=h_canvas.yview)
    h_runs_inner = tk.Frame(h_canvas, bg="white", padx=10, pady=8)
    h_runs_inner.bind("<Configure>", lambda _: h_canvas.configure(scrollregion=h_canvas.bbox("all")))
    h_canvas.create_window((0, 0), window=h_runs_inner, anchor="nw")
    h_canvas.configure(yscrollcommand=h_scroll.set)
    h_canvas.pack(side="left", fill="both", expand=True)
    h_scroll.pack(side="right", fill="y")

    # Task & verification group selectors
    h_form = tk.Frame(hframe, bg=bg)
    h_form.pack(fill="x", pady=(2, 8))
    h_form.columnconfigure(1, weight=1)
    h_form.columnconfigure(3, weight=1)

    tk.Label(h_form, text="归入任务：", bg=bg, fg=ink).grid(row=0, column=0, sticky="w", pady=3)
    h_task_combo = ttk.Combobox(h_form, state="readonly")
    h_task_combo.grid(row=0, column=1, sticky="ew", padx=(4, 12), pady=3)
    tk.Label(h_form, text="新任务名称：", bg=bg, fg=muted).grid(row=0, column=2, sticky="w", pady=3)
    h_task_entry_var = tk.StringVar()
    h_task_entry = tk.Entry(h_form, textvariable=h_task_entry_var, relief="solid", bd=1, bg="white", fg=ink)
    h_task_entry.grid(row=0, column=3, sticky="ew", padx=(4, 0), pady=3, ipady=2)

    tk.Label(h_form, text="验证组：", bg=bg, fg=ink).grid(row=1, column=0, sticky="w", pady=3)
    h_group_combo = ttk.Combobox(h_form, state="readonly")
    h_group_combo.grid(row=1, column=1, sticky="ew", padx=(4, 12), pady=3)
    tk.Label(h_form, text="新验证组名称：", bg=bg, fg=muted).grid(row=1, column=2, sticky="w", pady=3)
    h_group_entry_var = tk.StringVar(value="常规验证")
    h_group_entry = tk.Entry(h_form, textvariable=h_group_entry_var, relief="solid", bd=1, bg="white", fg=ink)
    h_group_entry.grid(row=1, column=3, sticky="ew", padx=(4, 0), pady=3, ipady=2)

    h_actions = tk.Frame(hframe, bg=bg)
    h_actions.pack(fill="x", pady=(4, 8))

    # Active links & undo row
    h_undo_frame = tk.Frame(hframe, bg=bg)
    h_undo_frame.pack(fill="x", pady=(6, 4))
    tk.Label(h_undo_frame, text="已生效关联：", bg=bg, fg=muted).pack(side="left")
    h_links_combo = ttk.Combobox(h_undo_frame, state="readonly")
    h_links_combo.pack(side="left", fill="x", expand=True, padx=(6, 8))

    h_notice = tk.Label(hframe, text="仅改变时间线导航分组，不改写原始批次或证据；可随时撤销。",
                        bg=bg, fg=muted, anchor="w", justify="left", wraplength=780)
    h_notice.pack(fill="x", pady=(6, 0))

    NEW_TASK_LABEL = "（新建任务）"
    NEW_GROUP_LABEL = "（新建验证组）"

    def sync_group_combo(*_):
        t_idx = h_task_combo.current()
        if 0 <= t_idx < len(h_state["tasks"]):
            tid, _ = h_state["tasks"][t_idx]
            h_task_entry.configure(state="disabled")
            groups = h_state["groups_by_task"].get(tid, [])
        else:
            h_task_entry.configure(state="normal")
            groups = []
        g_vals = [f"{gtitle} ({gid})" for gid, gtitle in groups] + [NEW_GROUP_LABEL]
        h_group_combo.configure(values=g_vals, state="readonly")
        h_group_combo.current(0 if groups else len(g_vals) - 1)
        sync_group_entry()

    def sync_group_entry(*_):
        t_idx = h_task_combo.current()
        groups = h_state["groups_by_task"].get(h_state["tasks"][t_idx][0], []) if 0 <= t_idx < len(h_state["tasks"]) else []
        g_idx = h_group_combo.current()
        if 0 <= g_idx < len(groups):
            h_group_entry.configure(state="disabled")
        else:
            h_group_entry.configure(state="normal")
            if not h_group_entry_var.get().strip():
                h_group_entry_var.set("常规验证")

    def show_candidate(*_):
        for child in h_runs_inner.winfo_children():
            child.destroy()
        h_state["check_vars"] = []
        filtered = h_state["filtered"]
        idx = h_picker.current()
        cand = filtered[idx] if filtered and 0 <= idx < len(filtered) else None
        h_state["current"] = cand
        if not cand:
            h_meta.configure(text="当前没有待整理的候选分组")
            h_confirm_btn.configure(state="disabled")
            h_task_combo.configure(values=[], state="disabled")
            h_group_combo.configure(values=[], state="disabled")
            h_task_entry.configure(state="disabled")
            h_group_entry.configure(state="disabled")
            return
        h_confirm_btn.configure(state="normal")
        scope_map = [("plan_id", "所属计划"), ("dataset_ref", "数据集"), ("protocol_ref", "协议"), ("config_version", "配置版本")]
        scope_parts = [f"{lbl}：{cand['scope'][k]}" for k, lbl in scope_map if cand["scope"].get(k)]
        h_meta.configure(text="  ·  ".join(scope_parts) or "未记录数据/协议/配置版本")
        for run in cand["members"]:
            var = tk.BooleanVar(value=True)
            h_state["check_vars"].append((run["batch_id"], var))
            seq = run["sequences"][-1]
            prefix = "⚠ " if run.get("had_exception") else ""
            rname = f"{run['run_name']} ({run['batch_id']})" if run.get("run_name") and run["run_name"] != run["batch_id"] else run["batch_id"]
            text = f"{prefix}{rname}  ·  #{seq}  ({run['execution_status']} / {run['verification_status']})"
            cb = tk.Checkbutton(h_runs_inner, text=text, variable=var, bg="white",
                                fg="#b52e30" if run.get("had_exception") else ink,
                                anchor="w", activebackground="white")
            cb.pack(fill="x", anchor="w", pady=1)

        prev = h_state["preview"]
        rows_dir, _ = group_directory(h_state["events"], prev["project_uuid"], prev["selected_seq"], cand["scope"]["plan_id"])
        rows_dir = [r for r in rows_dir if group_scope(r) == group_scope(cand["scope"])]
        tasks_map: dict[str, str] = {}
        groups_by_task: dict[str, list[tuple[str, str]]] = {}
        for r in rows_dir:
            tasks_map.setdefault(r["task_id"], r["task_title"])
            glist = groups_by_task.setdefault(r["task_id"], [])
            if (r["group_id"], r["group_title"]) not in glist:
                glist.append((r["group_id"], r["group_title"]))
        h_state["tasks"] = list(tasks_map.items())
        h_state["groups_by_task"] = groups_by_task
        t_vals = [f"{ttitle} ({tid})" for tid, ttitle in h_state["tasks"]] + [NEW_TASK_LABEL]
        h_task_combo.configure(values=t_vals, state="readonly")
        h_task_combo.current(len(t_vals) - 1)
        h_task_entry_var.set(cand.get("display_title") or cand["scope"]["plan_id"])
        sync_group_combo()

    def apply_history_filter(*_):
        prev = h_state["preview"]
        cands = (prev or {}).get("candidates", [])
        q = h_search_var.get().strip().lower()
        only_exc = h_only_exc.get()
        filtered = []
        for c in cands:
            if only_exc and not (c.get("exception_runs", 0) > 0):
                continue
            if q:
                hay = " ".join(str(x) for x in [
                    c.get("display_title"), c.get("date_span"), c.get("plan_title"),
                    c["scope"].get("plan_id"), c["scope"].get("config_version"),
                    c["scope"].get("dataset_ref"), c["scope"].get("protocol_ref"),
                    *(m["batch_id"] + " " + m.get("run_name", "") for m in c["members"]),
                ] if x).lower()
                if q not in hay:
                    continue
            filtered.append(c)
        h_state["filtered"] = filtered
        h_picker.configure(values=[f"{i+1}/{len(filtered)}  {_format_candidate_label(c)}" for i, c in enumerate(filtered)],
                           state="readonly" if filtered else "disabled")
        if filtered:
            h_picker.current(0)
        else:
            h_picker.set("")
        show_candidate()

    def refresh_history():
        state = ledger.fetch_all_state()
        uid = state["meta"].get("project_uuid")
        seq = state["meta"]["ledger_seq"]
        prev = preview_history(state["events"], uid, seq, project_name=state["meta"].get("project_name"))
        h_state["events"] = state["events"]
        h_state["preview"] = prev
        h_state["active_links"] = prev.get("active_links", [])
        link_labels = [
            f"{lk['timeline_group']['task_title']} / {lk['timeline_group']['group_title']} ({len(lk['batch_ids'])} 次运行)"
            for lk in h_state["active_links"]
        ]
        h_links_combo.configure(values=link_labels, state="readonly" if link_labels else "disabled")
        if link_labels:
            h_links_combo.current(0)
            h_undo_btn.configure(state="normal")
        else:
            h_links_combo.set("")
            h_undo_btn.configure(state="disabled")
        apply_history_filter()

    def confirm_group():
        cand = h_state["current"]
        prev = h_state["preview"]
        if not cand or not prev:
            return
        selected = [bid for bid, var in h_state["check_vars"] if var.get()]
        if len(selected) < 2:
            messagebox.showerror("请选择至少 2 次运行", "归组至少需要勾选 2 个批次。", parent=win)
            return
        t_idx = h_task_combo.current()
        if 0 <= t_idx < len(h_state["tasks"]):
            tid, ttitle = h_state["tasks"][t_idx]
        else:
            ttitle = h_task_entry_var.get().strip()
            if not valid_label(ttitle):
                messagebox.showerror("请填写任务名称", "请输入有效的非空任务名称。", parent=win)
                return
            tid = f"tt-{uuid.uuid4().hex[:12]}"
        groups = h_state["groups_by_task"].get(tid, []) if 0 <= t_idx < len(h_state["tasks"]) else []
        g_idx = h_group_combo.current()
        if 0 <= g_idx < len(groups):
            gid, gtitle = groups[g_idx]
        else:
            gtitle = h_group_entry_var.get().strip()
            if not valid_label(gtitle):
                messagebox.showerror("请填写验证组名称", "请输入有效的非空验证组名称。", parent=win)
                return
            gid = f"tg-{uuid.uuid4().hex[:12]}"
        tag = dict(task_id=tid, task_title=ttitle, group_id=gid, group_title=gtitle)
        try:
            proposal = prepare_history_link(h_state["events"], prev["project_uuid"],
                                            batch_ids=selected, timeline_group=tag)
        except Exception as exc:
            messagebox.showerror("无法归组，请刷新后重试", str(exc), parent=win)
            return
        prompt = f"{proj_name}\n将 {len(selected)} 次运行归入：\n{ttitle} / {gtitle}\n\n仅改变时间线分组，可随时撤销。确认执行？"
        if not messagebox.askyesno("确认历史归组", prompt, default="no", parent=win):
            return
        try:
            ledger.confirm_history_link(proposal, actor="human_approver")
        except Exception as exc:
            messagebox.showerror("归组未完成（账本可能已更新）", str(exc), parent=win)
            refresh_history()
            return
        h_notice.configure(text=f"已归组：{ttitle} / {gtitle}（{len(selected)} 次运行）", fg="#08734f")
        refresh_history()

    def undo_selected_link():
        links = h_state["active_links"]
        prev = h_state["preview"]
        idx = h_links_combo.current()
        if not prev or not (0 <= idx < len(links)):
            return
        lk = links[idx]
        try:
            proposal = prepare_history_link(h_state["events"], prev["project_uuid"], undo=lk["link_event_id"])
        except Exception as exc:
            messagebox.showerror("无法撤销", str(exc), parent=win)
            return
        prompt = f"{proj_name}\n撤销关联：{lk['timeline_group']['task_title']} / {lk['timeline_group']['group_title']}\n（{len(lk['batch_ids'])} 次运行）\n\n确认撤销？"
        if not messagebox.askyesno("确认撤销关联", prompt, default="no", parent=win):
            return
        try:
            ledger.confirm_history_link(proposal, actor="human_approver")
        except Exception as exc:
            messagebox.showerror("撤销未完成（账本可能已更新）", str(exc), parent=win)
            refresh_history()
            return
        h_notice.configure(text=f"已撤销：{lk['timeline_group']['task_title']} / {lk['timeline_group']['group_title']}", fg="#08734f")
        refresh_history()

    h_confirm_btn = button(h_actions, "确认归组", confirm_group, primary=True)
    h_undo_btn = tk.Button(h_undo_frame, text="撤销选中关联", command=undo_selected_link, relief="flat",
                           padx=12, pady=4, fg="#b52e30", bg="#e5e9f0", cursor="hand2")
    h_undo_btn.pack(side="right")

    h_picker.bind("<<ComboboxSelected>>", show_candidate)
    h_task_combo.bind("<<ComboboxSelected>>", sync_group_combo)
    h_group_combo.bind("<<ComboboxSelected>>", sync_group_entry)
    h_search_var.trace_add("write", apply_history_filter)

    def refresh_all():
        refresh_proposals()
        refresh_history()

    ttk.Button(top, text="刷新", command=refresh_all).pack(side="right")
    win.protocol("WM_DELETE_WINDOW", lambda: win.destroy() if not editing or messagebox.askyesno(
        "关闭", "放弃未保存的编辑？", default="no", parent=win) else None)
    refresh_all()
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
        messagebox.showerror("无法打开本地人工审阅", str(exc))
