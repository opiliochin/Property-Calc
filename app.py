"""혼합 유체 물성 계산기 (GUI)

실행: python app.py
"""
import csv
import json
import os
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import engine
import flow as F
import pipe
import units as U

APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0] if getattr(sys, "frozen", False) else __file__))
SETTINGS = os.path.join(APP_DIR, "settings.json")
FONT = ("Malgun Gothic", 10)
FONT_B = ("Malgun Gothic", 10, "bold")

DEFAULT_STATE = {
    "basis": "mole",
    "components": [["Hydrogen", "50"], ["Ammonia", "20"], ["Nitrogen", "30"]],
    "T": "25", "T_unit": "°C",
    "P": "10", "P_unit": "bar(a)",
    "digits": 6,
    "preset": "SI (kJ, bar)",
    "units": dict(U.PRESETS["SI (kJ, bar)"]),
    "flow": "1000", "flow_unit": "Nm³/h (0°C)", "std_basis": "ideal",
    "pipe_id": "", "pipe_unit": "mm",
}
MAX_COMPONENTS = engine.MAX_COMPONENTS
PHASE_COLOR = {"V": "#1565c0", "L": "#2e7d32", "TP": "#e65100", "SC": "#6a1b9a"}
STD_BASIS = {"ideal": "이상기체 (22.414 Nm³/kmol)", "real": "실제기체 (상태방정식)"}


def load_state():
    st = json.loads(json.dumps(DEFAULT_STATE))
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            saved = json.load(f)
        st.update({k: v for k, v in saved.items() if k in st})
        st["units"] = {**DEFAULT_STATE["units"], **saved.get("units", {})}
    except Exception:
        pass
    return st


# ====================================================================== 성분 선택 콤보박스
class FluidCombo(ttk.Combobox):
    """타이핑하면 이름/화학식/한글명/별칭으로 목록을 걸러주는 콤보박스"""

    def __init__(self, master, catalog, **kw):
        self.catalog = catalog
        self.all_disp = [d for d, _, _ in catalog]
        super().__init__(master, values=self.all_disp, font=FONT, **kw)
        self.bind("<KeyRelease>", self._filter)

    def _filter(self, event):
        if event.keysym in ("Up", "Down", "Return", "Escape", "Tab"):
            return
        q = self.get().strip().lower()
        if not q:
            self["values"] = self.all_disp
            return
        hits = [d for d, _, key in self.catalog if q in key or q in d.lower()]
        self["values"] = hits or self.all_disp

    def fluid_name(self):
        """현재 입력을 CoolProp 유체명으로 해석. 실패 시 None"""
        text = self.get().strip()
        if not text:
            return None
        low = text.lower()
        for d, name, key in self.catalog:
            if text == d or low == name.lower():
                return name
        # 화학식/한글/별칭 정확 일치
        for d, name, key in self.catalog:
            tokens = set(t.strip() for t in key.replace(",", " ").split())
            if low in tokens:
                return name
        return None

    def set_name(self, name):
        self.set(name)
        resolved = self.fluid_name() or name      # 별칭(Propane 등)도 표시명으로 맞춤
        for d, n, _ in self.catalog:
            if n == resolved:
                self.set(d)
                return


# ====================================================================== 메인 앱
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"혼합 유체 물성 계산기  (CoolProp {engine.coolprop_version()})")
        self.geometry("1180x870")
        self.minsize(1040, 780)
        try:
            ttk.Style().theme_use("vista")
        except tk.TclError:
            pass
        ttk.Style().configure(".", font=FONT)
        ttk.Style().configure("Head.TLabel", font=FONT_B)
        ttk.Style().configure("Calc.TButton", font=FONT_B, padding=6)

        self.catalog = engine.fluid_catalog()
        self.cfg = load_state()
        self.result = None
        self._ref_cache = {}
        self.rows = []          # [(frame, combo, entry_var)]
        self.out_rows = {}      # key -> (value_var, unit_combo, qty)

        self._build()
        self._load_into_ui()
        self.bind("<Return>", lambda e: self.calculate())
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------ UI 구성
    def _build(self):
        root = ttk.Frame(self, padding=10)
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=0)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)

        left = ttk.Frame(root)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 10))
        right = ttk.Frame(root)
        right.grid(row=0, column=1, sticky="nsew")

        # ---- 조성
        comp = ttk.LabelFrame(left, text=" ① 유체 조성 ", padding=8)
        comp.pack(fill="x")
        bf = ttk.Frame(comp)
        bf.pack(fill="x")
        self.basis = tk.StringVar(value="mole")
        ttk.Radiobutton(bf, text="몰분율 (mol)", variable=self.basis, value="mole",
                        command=self._update_sum).pack(side="left")
        ttk.Radiobutton(bf, text="질량분율 (mass)", variable=self.basis, value="mass",
                        command=self._update_sum).pack(side="left", padx=10)
        ttk.Label(comp, text="※ 분율 또는 % 아무거나 입력하세요. 합계가 1(100)이 아니면 자동 정규화됩니다.\n"
                             "※ 성분명은 영문명·화학식(NH3)·한글명(암모니아)으로 검색할 수 있습니다.",
                  foreground="#666").pack(anchor="w", pady=(4, 4))

        hdr = ttk.Frame(comp)
        hdr.pack(fill="x")
        ttk.Label(hdr, text="성분", width=34, style="Head.TLabel").pack(side="left")
        ttk.Label(hdr, text="분율", width=10, style="Head.TLabel").pack(side="left")
        self.rows_frame = ttk.Frame(comp)
        self.rows_frame.pack(fill="x")

        af = ttk.Frame(comp)
        af.pack(fill="x", pady=(6, 0))
        self.add_btn = ttk.Button(af, text="+ 성분 추가", command=lambda: self._add_row())
        self.add_btn.pack(side="left")
        ttk.Button(af, text="정규화", command=self._normalize).pack(side="left", padx=4)
        self.count_lbl = ttk.Label(af, text="", foreground="#666")
        self.count_lbl.pack(side="left", padx=6)
        self.sum_lbl = ttk.Label(af, text="합계: -")
        self.sum_lbl.pack(side="right")

        # ---- 조건
        cond = ttk.LabelFrame(left, text=" ② 조건 ", padding=8)
        cond.pack(fill="x", pady=10)
        self.T = tk.StringVar()
        self.P = tk.StringVar()
        ttk.Label(cond, text="온도").grid(row=0, column=0, sticky="w")
        ttk.Entry(cond, textvariable=self.T, width=14, font=FONT).grid(row=0, column=1, padx=6, pady=3)
        self.T_unit = ttk.Combobox(cond, values=U.labels("temperature"), width=13, state="readonly", font=FONT)
        self.T_unit.grid(row=0, column=2)
        self.T_unit.bind("<<ComboboxSelected>>", lambda e: self._convert_input("temperature", self.T, self.T_unit))
        ttk.Label(cond, text="압력").grid(row=1, column=0, sticky="w")
        ttk.Entry(cond, textvariable=self.P, width=14, font=FONT).grid(row=1, column=1, padx=6, pady=3)
        self.P_unit = ttk.Combobox(cond, values=U.labels("pressure"), width=13, state="readonly", font=FONT)
        self.P_unit.grid(row=1, column=2)
        self.P_unit.bind("<<ComboboxSelected>>", lambda e: self._convert_input("pressure", self.P, self.P_unit))
        ttk.Label(cond, text="(a)=절대압, (g)=게이지압 (대기압 101.325 kPa 기준)",
                  foreground="#666").grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self._last_unit = {}

        # ---- 유량
        fl = ttk.LabelFrame(left, text=" ③ 유량 · 배관 (선택) ", padding=8)
        fl.pack(fill="x", pady=(0, 10))
        self.flow_val = tk.StringVar()
        ttk.Label(fl, text="유량").grid(row=0, column=0, sticky="w")
        ttk.Entry(fl, textvariable=self.flow_val, width=14, font=FONT).grid(row=0, column=1, padx=6, pady=3)
        self.flow_unit = ttk.Combobox(fl, values=F.labels(), width=16, state="readonly", font=FONT)
        self.flow_unit.grid(row=0, column=2)
        ttk.Label(fl, text="표준상태").grid(row=1, column=0, sticky="w")
        self.std_basis = ttk.Combobox(fl, values=list(STD_BASIS.values()), width=31, state="readonly", font=FONT)
        self.std_basis.grid(row=1, column=1, columnspan=2, sticky="w", padx=6, pady=3)
        ttk.Label(fl, text="배관 내경").grid(row=2, column=0, sticky="w")
        self.pipe_id = tk.StringVar()
        ttk.Entry(fl, textvariable=self.pipe_id, width=14, font=FONT).grid(row=2, column=1, padx=6, pady=3)
        self.pipe_unit = ttk.Combobox(fl, values=pipe.diameter_labels(), width=16, state="readonly", font=FONT)
        self.pipe_unit.grid(row=2, column=2)
        ttk.Label(fl, text="유량을 계산된 밀도·몰질량으로 모든 단위로 환산하고, 내경을 넣으면 유속·Re를 "
                           "계산합니다 (→ '유량·유속' 탭).",
                  foreground="#666", wraplength=420).grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.pipe_id.trace_add("write", lambda *a: self._refresh_flow())
        self.pipe_unit.bind("<<ComboboxSelected>>", lambda e: self._refresh_flow())
        self.flow_val.trace_add("write", lambda *a: self._refresh_flow())
        self.flow_unit.bind("<<ComboboxSelected>>", lambda e: self._refresh_flow())
        self.std_basis.bind("<<ComboboxSelected>>", lambda e: self._refresh_flow())

        ttk.Button(left, text="계산  (Enter)", style="Calc.TButton",
                   command=self.calculate).pack(fill="x")

        # ---- 결과 (오른쪽)
        top = ttk.Frame(right)
        top.pack(fill="x")
        ttk.Label(top, text="결과", style="Head.TLabel").pack(side="left")
        ttk.Label(top, text="단위 프리셋").pack(side="left", padx=(20, 2))
        self.preset = ttk.Combobox(top, values=list(U.PRESETS), width=20, state="readonly")
        self.preset.pack(side="left")
        self.preset.bind("<<ComboboxSelected>>", lambda e: self._apply_preset())
        ttk.Label(top, text="유효숫자").pack(side="left", padx=(12, 2))
        self.digits = tk.IntVar(value=6)
        sp = ttk.Spinbox(top, from_=3, to=10, width=4, textvariable=self.digits, command=self._refresh_values)
        sp.pack(side="left")
        sp.bind("<KeyRelease>", lambda e: self._refresh_values())
        ttk.Button(top, text="CSV 저장", command=self.save_csv).pack(side="right")
        ttk.Button(top, text="결과 복사", command=self.copy_results).pack(side="right", padx=4)

        self.cond_lbl = ttk.Label(right, text="", foreground="#1a4d8f")
        self.cond_lbl.pack(fill="x", pady=(6, 0))
        self.badge = tk.Label(right, text="", font=("Malgun Gothic", 11, "bold"), anchor="w",
                              fg="white", bg=self.cget("bg"), padx=8, pady=3)
        self.badge.pack(fill="x", pady=(2, 4))

        self.nb = ttk.Notebook(right)
        self.nb.pack(fill="x")
        grid = ttk.Frame(self.nb, padding=6)
        self.nb.add(grid, text="  물성 결과  ")

        # 상 판정 탭
        pt = ttk.Frame(self.nb, padding=6)
        self.nb.add(pt, text="  상 판정 (기액)  ")
        self.phase_tree = ttk.Treeview(pt, columns=("value",), height=11)
        self.phase_tree.heading("#0", text="항목")
        self.phase_tree.heading("value", text="값")
        self.phase_tree.column("#0", width=300)
        self.phase_tree.column("value", width=300, anchor="e")
        self.phase_tree.pack(fill="x")
        ttk.Label(pt, text="2상일 때 기액 조성 (몰 %)", style="Head.TLabel").pack(anchor="w", pady=(8, 2))
        self.vle_tree = ttk.Treeview(pt, columns=("name", "z", "x", "y"), show="headings", height=6)
        for c, t, w in (("name", "성분", 200), ("z", "전체", 120), ("x", "액상", 120), ("y", "기상", 120)):
            self.vle_tree.heading(c, text=t)
            self.vle_tree.column(c, width=w, anchor="w" if c == "name" else "e")
        self.vle_tree.pack(fill="x")
        self.phase_note = ttk.Label(pt, text="", foreground="#555", wraplength=640, justify="left")
        self.phase_note.pack(fill="x", pady=(8, 0))

        # 유량·유속 탭
        ft = ttk.Frame(self.nb, padding=6)
        self.nb.add(ft, text="  유량·유속  ")
        self.flow_info = ttk.Label(ft, text="", foreground="#1a4d8f", wraplength=600)
        self.flow_info.pack(fill="x", pady=(0, 4))
        self.flow_tree = ttk.Treeview(ft, columns=("value",), height=22)
        self.flow_tree.heading("#0", text="단위")
        self.flow_tree.heading("value", text="값")
        self.flow_tree.column("#0", width=260)
        self.flow_tree.column("value", width=220, anchor="e")
        self.flow_tree.tag_configure("input", background="#e6f0ff")
        self.flow_tree.tag_configure("group", font=FONT_B)
        fsb = ttk.Scrollbar(ft, orient="vertical", command=self.flow_tree.yview)
        self.flow_tree.configure(yscrollcommand=fsb.set)
        fsb.pack(side="right", fill="y")
        self.flow_tree.pack(side="left", fill="both", expand=True)

        # 조성 환산 탭
        ct = ttk.Frame(self.nb, padding=6)
        self.nb.add(ct, text="  조성 환산  ")
        self.comp_tree = ttk.Treeview(ct, columns=("name", "mol", "mass"), show="headings", height=12)
        for c, t, w in (("name", "성분", 220), ("mol", "몰 %", 140), ("mass", "질량 %", 140)):
            self.comp_tree.heading(c, text=t)
            self.comp_tree.column(c, width=w, anchor="w" if c == "name" else "e")
        self.comp_tree.pack(fill="both", expand=True)

        grid.columnconfigure(1, weight=1)
        ttk.Label(grid, text="물성", style="Head.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(grid, text="값", style="Head.TLabel").grid(row=0, column=1, sticky="w")
        ttk.Label(grid, text="단위 (선택하면 즉시 변환)", style="Head.TLabel").grid(row=0, column=2, sticky="w")
        for i, (key, name, qty) in enumerate(engine.PROPERTIES, start=1):
            ttk.Label(grid, text=name).grid(row=i, column=0, sticky="w", padx=(0, 10), pady=1)
            var = tk.StringVar(value="")
            e = ttk.Entry(grid, textvariable=var, state="readonly", font=("Consolas", 10))
            e.grid(row=i, column=1, sticky="ew", padx=(0, 8), pady=1)
            cb = None
            if qty is not None:
                cb = ttk.Combobox(grid, values=U.labels(qty), width=18, state="readonly")
                cb.grid(row=i, column=2, sticky="w", pady=1)
                if len(U.labels(qty)) == 1:
                    cb.configure(state="disabled")
                cb.bind("<<ComboboxSelected>>", lambda ev, q=qty: self._unit_changed(ev, q))
            self.out_rows[key] = (var, cb, qty)

        wf = ttk.LabelFrame(right, text=" 메시지 ", padding=4)
        wf.pack(fill="both", expand=True, pady=(8, 0))
        self.msg = tk.Text(wf, height=6, wrap="word", font=FONT, relief="flat", background="#fafafa")
        self.msg.pack(fill="both", expand=True)
        self.msg.tag_configure("warn", foreground="#b35c00")
        self.msg.tag_configure("err", foreground="#c00000")
        self.msg.tag_configure("info", foreground="#555")

    # ------------------------------------------------------------------ 조성 행
    def _add_row(self, name="", frac=""):
        if len(self.rows) >= MAX_COMPONENTS:
            return
        f = ttk.Frame(self.rows_frame)
        f.pack(fill="x", pady=1)
        cb = FluidCombo(f, self.catalog, width=32)
        cb.pack(side="left")
        if name:
            cb.set_name(name)
        var = tk.StringVar(value=frac)
        var.trace_add("write", lambda *a: self._update_sum())
        ttk.Entry(f, textvariable=var, width=10, font=FONT).pack(side="left", padx=4)
        row = (f, cb, var)
        ttk.Button(f, text="✕", width=3, command=lambda: self._remove_row(row)).pack(side="left")
        self.rows.append(row)
        self._update_sum()
        self._update_count()

    def _remove_row(self, row):
        row[0].destroy()
        self.rows.remove(row)
        self._update_sum()
        self._update_count()

    def _update_count(self):
        n = len(self.rows)
        self.add_btn.configure(state="disabled" if n >= MAX_COMPONENTS else "normal")
        self.count_lbl.configure(text=f"{n}/{MAX_COMPONENTS}" + ("  (최대)" if n >= MAX_COMPONENTS else ""))

    def _fractions(self):
        vals = []
        for _, _, var in self.rows:
            try:
                vals.append(float(var.get()))
            except ValueError:
                vals.append(None)
        return vals

    def _update_sum(self):
        vals = [v for v in self._fractions() if v is not None]
        s = sum(vals)
        self.sum_lbl.configure(text=f"합계: {s:g}",
                               foreground="#1a7f37" if abs(s - 1) < 1e-9 or abs(s - 100) < 1e-7 else "#b35c00")

    def _normalize(self):
        vals = self._fractions()
        s = sum(v for v in vals if v is not None)
        if s <= 0:
            return
        for (_, _, var), v in zip(self.rows, vals):
            if v is not None:
                var.set(f"{v / s:.6g}")

    # ------------------------------------------------------------------ 단위
    def _convert_input(self, qty, var, combo):
        """입력 단위를 바꾸면 입력값도 같은 물리량으로 환산"""
        new = combo.get()
        old = self._last_unit.get(qty, new)
        self._last_unit[qty] = new
        try:
            v = float(var.get())
        except ValueError:
            return
        si = U.get(qty, old).to_si(v)
        var.set(f"{U.get(qty, new).from_si(si):.6g}")

    def _unit_changed(self, event, qty):
        # 같은 종류(예: Cp, Cv, s)는 함께 바뀌도록
        label = event.widget.get()
        self.cfg["units"][qty] = label
        for var, cb, q in self.out_rows.values():
            if q == qty and cb is not None:
                cb.set(label)
        self.preset.set("(사용자 지정)")
        self._refresh_values()

    def _apply_preset(self):
        p = U.PRESETS.get(self.preset.get())
        if not p:
            return
        self.cfg["units"].update(p)
        self._sync_unit_combos()
        self._refresh_values()

    def _sync_unit_combos(self):
        for key, (var, cb, qty) in self.out_rows.items():
            if cb is not None:
                cb.set(self.cfg["units"].get(qty, U.labels(qty)[0]))

    # ------------------------------------------------------------------ 계산
    def _components(self):
        comps, bad = [], []
        for i, (_, cb, var) in enumerate(self.rows, start=1):
            txt, fr = cb.get().strip(), var.get().strip()
            if not txt and not fr:
                continue
            name = cb.fluid_name()
            if name is None:
                bad.append(f"{i}행 성분 '{txt}'을(를) 찾을 수 없습니다.")
                continue
            try:
                x = float(fr)
            except ValueError:
                bad.append(f"{i}행 분율 '{fr}'이(가) 숫자가 아닙니다.")
                continue
            if x < 0:
                bad.append(f"{i}행 분율이 음수입니다.")
                continue
            comps.append((name, x))
        return comps, bad

    def calculate(self):
        comps, bad = self._components()
        if bad:
            messagebox.showerror("입력 오류", "\n".join(bad))
            return
        try:
            T = U.get("temperature", self.T_unit.get()).to_si(float(self.T.get()))
            P = U.get("pressure", self.P_unit.get()).to_si(float(self.P.get()))
        except ValueError:
            messagebox.showerror("입력 오류", "온도와 압력을 숫자로 입력하세요.")
            return

        self.config(cursor="watch")
        self.update_idletasks()
        try:
            res = engine.compute(comps, self.basis.get(), T, P)
        except Exception as e:
            self.result = None
            self._clear_outputs()
            self._show_messages([], [str(e)])
            return
        finally:
            self.config(cursor="")

        res.T, res.P = T, P
        self.result = res
        self._ref_cache = {}
        self.cond_lbl.configure(
            text=f"조건: T = {self.T.get()} {self.T_unit.get()} ({T:.2f} K),  "
                 f"P = {self.P.get()} {self.P_unit.get()} ({P / 1e5:.5g} bar(a))")
        self.comp_tree.delete(*self.comp_tree.get_children())
        for (n, x), (_, w) in zip(res.mole_fractions, res.mass_fractions):
            self.comp_tree.insert("", "end", values=(n, f"{x * 100:.4f}", f"{w * 100:.4f}"))
        self._refresh_values()
        self._refresh_flow()
        names = {k: n for k, n, _ in engine.PROPERTIES}
        errs = [f"{names.get(k, k)}: 계산 불가 ({v})" for k, v in res.errors.items()
                if k not in ("Tc", "Pc") and "2상" not in v]
        self._show_messages(res.warnings, errs)

    def _digits(self):
        try:
            return max(3, min(10, int(self.digits.get())))
        except (tk.TclError, ValueError):
            return 6

    def _fmt(self, v):
        d = self._digits()
        if v == 0:
            return "0"
        a = abs(v)
        if 1e-4 <= a < 10 ** d:
            return f"{v:.{d}g}"
        return f"{v:.{d - 1}e}"

    def _clear_outputs(self):
        for var, cb, q in self.out_rows.values():
            var.set("")
        self.cond_lbl.configure(text="")
        self.comp_tree.delete(*self.comp_tree.get_children())
        self._refresh_flow()
        self._refresh_phase()

    def _refresh_values(self):
        res = self.result
        if res is None:
            return
        self._refresh_flow()
        self._refresh_phase()
        for key, (var, cb, qty) in self.out_rows.items():
            if key in res.values:
                v = res.values[key]
                if key == "phase" and res.phase_info:
                    var.set(engine.VERDICT_KO[res.phase_info["verdict"]])
                elif qty is None:
                    var.set(v)
                else:
                    var.set(self._fmt(U.get(qty, cb.get()).from_si(v, res.M)))
            elif key in res.errors:
                var.set("— " + ("2상 영역에서 정의되지 않음" if "2상" in res.errors[key] else "계산 불가"))
            else:
                var.set("")

    # ------------------------------------------------------------------ 유량
    def _std_basis_key(self):
        for k, v in STD_BASIS.items():
            if v == self.std_basis.get():
                return k
        return "ideal"

    def _ref_density(self, key):
        """표준상태 밀도. 실제기체 기준이면 상태방정식, 실패/비기체면 이상기체로 대체"""
        res = self.result
        if self._std_basis_key() == "ideal":
            return F.ideal_ref_density(res.M, key)
        if key not in self._ref_cache:
            _, T, P = F.REFS[key]
            try:
                rho, ph = engine.density(res.mole_fractions, T, P)
                gas = ph in (engine.CP.iphase_gas, engine.CP.iphase_supercritical_gas,
                             engine.CP.iphase_supercritical)
                self._ref_cache[key] = (rho, None if gas else "기준상태에서 기체가 아님")
            except Exception:
                self._ref_cache[key] = (F.ideal_ref_density(res.M, key), "계산 실패 → 이상기체 값 사용")
        return self._ref_cache[key][0]

    def _flow_rows(self):
        """[(그룹명, [(단위, 값문자열)])] 또는 (None, 안내문)"""
        res = self.result
        if res is None:
            return None, "계산 후 표시됩니다."
        txt = self.flow_val.get().strip()
        if not txt:
            return None, "왼쪽 ③에 유량을 입력하면 모든 유량 단위로 환산됩니다."
        try:
            v = float(txt)
        except ValueError:
            return None, f"유량 '{txt}'이(가) 숫자가 아닙니다."
        ctx = F.FlowContext(res.M, res.values.get("rho"), self._ref_density)
        try:
            mdot = ctx.to_kg_s(v, self.flow_unit.get())
        except Exception as e:
            return None, f"환산 불가: {e}"
        groups = []
        for kind, gname in F.GROUPS:
            if kind == "std":
                gname += " — " + ("이상기체 기준" if self._std_basis_key() == "ideal" else "실제기체 기준")
            items = []
            for label in F.labels():
                if F.unit_info(label)[1] != kind:
                    continue
                try:
                    items.append((label, self._fmt(ctx.from_kg_s(mdot, label))))
                except Exception:
                    items.append((label, "— 계산 불가"))
            groups.append((gname, items))
        pg = self._pipe_group(mdot)
        if pg:
            groups.insert(0, pg)
        return groups, None

    def _pipe_group(self, mdot):
        txt = self.pipe_id.get().strip()
        if not txt:
            return None
        res = self.result
        try:
            D = pipe.to_m(float(txt), self.pipe_unit.get())
            twophase = res.phase_info and res.phase_info.get("verdict") == "TP"
            r = pipe.velocity(mdot, res.values.get("rho"), D,
                              None if twophase else res.values.get("mu"),
                              None if twophase else res.values.get("w"))
        except Exception as e:
            return ("배관 유속", [("계산 불가", str(e))])
        f = self._fmt
        items = [
            ("내경 D", f"{f(D * 1000)} mm  ({f(D / 0.0254)} in)"),
            ("단면적 A", f"{f(r['A'])} m²"),
            ("실제 체적유량 Q", f"{f(r['Q'] * 3600)} m³/h"),
            ("유속 v", f"{f(r['v'])} m/s  ({f(r['v'] / 0.3048)} ft/s)"),
            ("질량유속 G", f"{f(r['G'])} kg/m²·s"),
            ("운동량 ρv²", f"{f(r['rho_v2'])} Pa (kg/m·s²)"),
        ]
        if "Re" in r:
            items.append(("레이놀즈 수 Re", f"{f(r['Re'])}  → {r['regime']}"))
        if "Mach" in r and res.phase_info and res.phase_info.get("verdict") in ("V", "SC"):
            items.append(("마하 수 v/a", f(r["Mach"])))
        title = f"배관 유속 (내경 {txt} {self.pipe_unit.get()})"
        if twophase:
            title += " — 2상 균질류 가정(평균 밀도), Re 미산정"
        return (title, items)

    def _refresh_flow(self):
        if not hasattr(self, "flow_tree"):
            return
        self.flow_tree.delete(*self.flow_tree.get_children())
        groups, note = self._flow_rows()
        if groups is None:
            self.flow_info.configure(text=note)
            return
        res = self.result
        info = (f"입력: {self.flow_val.get()} {self.flow_unit.get()}   |   운전 밀도 ρ = "
                f"{self._fmt(res.values['rho']) if 'rho' in res.values else '-'} kg/m³,  "
                f"M = {res.M * 1000:.4f} g/mol")
        notes = []
        if "2상" in str(res.values.get("phase", "")):
            notes.append("2상 영역: 실제 체적유량은 기액 평균 밀도 기준입니다.")
        for key, (_, why) in getattr(self, "_ref_cache", {}).items():
            if why and self._std_basis_key() == "real":
                notes.append(f"표준상태 {F.REFS[key][0]}: {why}")
        if groups and groups[0][0].startswith("배관 유속"):
            v = dict(groups[0][1]).get("유속 v")
            if v:
                info += f"   |   유속 {v}"
        self.flow_info.configure(text=info + ("\n" + "\n".join(notes) if notes else ""))
        sel = self.flow_unit.get()
        for gname, items in groups:
            g = self.flow_tree.insert("", "end", text=gname, open=True, tags=("group",))
            for label, val in items:
                self.flow_tree.insert(g, "end", text=label, values=(val,),
                                      tags=("input",) if label == sel else ())

    # ------------------------------------------------------------------ 상 판정
    def _t(self, K):
        u = self.cfg["units"].get("temperature", "°C")
        return f"{self._fmt(U.get('temperature', u).from_si(K))} {u}"

    def _p(self, Pa):
        u = self.cfg["units"].get("pressure", "bar(a)")
        return f"{self._fmt(U.get('pressure', u).from_si(Pa))} {u}"

    def _dT(self, K):
        u = self.cfg["units"].get("temperature", "°C")
        return f"{self._fmt(K * 1.8)} °F" if u in ("°F", "°R") else f"{self._fmt(K)} K"

    def _phase_rows(self):
        """[(항목, 값)] 상 판정 표"""
        res = self.result
        pi = res.phase_info if res else None
        if not pi:
            return []
        pure = len(res.mole_fractions) == 1
        v = pi["verdict"]
        rows = [("판정", engine.VERDICT_KO[v]),
                ("현재 조건", f"{self._t(res.T)},  {self._p(res.P)}")]
        dash = "— (해당 없음/찾지 못함)"
        if pure:
            rows.append(("포화온도 (현재 압력)", self._t(pi["T_dew"]) if "T_dew" in pi else "— (임계압력 이상)"))
            rows.append(("포화압력 (현재 온도)", self._p(pi["P_dew"]) if "P_dew" in pi else "— (임계온도 이상)"))
        else:
            rows.append(("기포점 온도 (현재 압력, 첫 기포)", self._t(pi["T_bubble"]) if "T_bubble" in pi else dash))
            rows.append(("이슬점 온도 (현재 압력, 첫 액적)", self._t(pi["T_dew"]) if "T_dew" in pi else dash))
            rows.append(("기포점 압력 (현재 온도)", self._p(pi["P_bubble"]) if "P_bubble" in pi else dash))
            rows.append(("이슬점 압력 (현재 온도)", self._p(pi["P_dew"]) if "P_dew" in pi else dash))
        if "subcool" in pi:
            rows.append(("과냉도 (기포점까지 여유)", self._dT(pi["subcool"])))
        if "superheat" in pi:
            rows.append(("과열도 (이슬점까지 여유)", self._dT(pi["superheat"])))
        if v == "TP":
            du = self.cfg["units"].get("density", "kg/m³")
            dens = lambda r: f"{self._fmt(U.get('density', du).from_si(r, res.M))} {du}"
            if "vapor_frac_mol" in pi:
                rows.append(("기상 분율 (몰 기준)", f"{self._fmt(pi['vapor_frac_mol'] * 100)} %"))
            if "vapor_frac_mass" in pi:
                rows.append(("기상 분율 (질량 기준)", f"{self._fmt(pi['vapor_frac_mass'] * 100)} %"))
            if "rho_liq" in pi:
                rows.append(("액상 밀도", dens(pi["rho_liq"])))
                rows.append(("기상 밀도", dens(pi["rho_vap"])))
        if "Tc" in pi:
            rows.append(("임계온도 Tc" + ("" if pure else " (혼합물)"), self._t(pi["Tc"])))
            rows.append(("임계압력 Pc" + ("" if pure else " (혼합물)"), self._p(pi["Pc"])))
        return rows

    def _phase_summary(self):
        res = self.result
        pi = res.phase_info if res else None
        if not pi:
            return None
        v = pi["verdict"]
        pure = len(res.mole_fractions) == 1
        txt = "상 판정: " + engine.VERDICT_KO[v]
        if "superheat" in pi:
            txt += f"   ·   과열도 {self._dT(pi['superheat'])} ({'포화' if pure else '이슬점'} {self._t(pi['T_dew'])})"
        elif "subcool" in pi:
            txt += f"   ·   과냉도 {self._dT(pi['subcool'])} ({'포화' if pure else '기포점'} {self._t(pi['T_bubble'])})"
        elif v == "TP" and "vapor_frac_mol" in pi:
            txt += f"   ·   기상 분율 {self._fmt(pi['vapor_frac_mol'] * 100)} mol%"
            if "vapor_frac_mass" in pi:
                txt += f" / {self._fmt(pi['vapor_frac_mass'] * 100)} wt%"
        return txt

    def _refresh_phase(self):
        self.phase_tree.delete(*self.phase_tree.get_children())
        self.vle_tree.delete(*self.vle_tree.get_children())
        res = self.result
        summary = self._phase_summary()
        if not summary:
            self.badge.configure(text="", bg=self.cget("bg"))
            self.phase_note.configure(text="" if res is None else "상 판정을 계산하지 못했습니다.")
            return
        pi = res.phase_info
        self.badge.configure(text=summary, bg=PHASE_COLOR[pi["verdict"]])
        for k, v in self._phase_rows():
            self.phase_tree.insert("", "end", text=k, values=(v,))
        if pi["verdict"] == "TP" and "x_liq" in pi:
            for (n, z), xl, yv in zip(res.mole_fractions, pi["x_liq"], pi["y_vap"]):
                self.vle_tree.insert("", "end", values=(n, f"{z * 100:.4f}", f"{xl * 100:.4f}", f"{yv * 100:.4f}"))
        notes = list(pi.get("notes", []))
        notes.append("판정 방법: 현재 T·P에서 상 안정성(flash) 계산 → 온도/압력을 바꿔가며 2상 경계를 탐색. "
                     "순수 유체는 포화곡선을 직접 사용합니다.")
        self.phase_note.configure(text="\n".join("• " + n for n in notes))

    def _show_messages(self, warns, errs):
        self.msg.configure(state="normal")
        self.msg.delete("1.0", "end")
        for e in errs:
            self.msg.insert("end", "✖ " + e + "\n", "err")
        for w in warns:
            self.msg.insert("end", "⚠ " + w + "\n", "warn")
        if not errs and not warns:
            self.msg.insert("end", "계산 완료.\n", "info")
        self.msg.insert("end", "\n엔탈피/엔트로피 기준상태는 CoolProp 기본값(유체별 IIR/NBP 등)이므로 "
                               "절대값보다 차이(Δh, Δs)로 사용하세요.", "info")
        self.msg.configure(state="disabled")

    # ------------------------------------------------------------------ 내보내기
    def _table(self):
        res = self.result
        rows = [["조건", f"T = {self.T.get()} {self.T_unit.get()}", ""],
                ["", f"P = {self.P.get()} {self.P_unit.get()}", ""],
                ["조성 (몰%)", ", ".join(f"{n} {x * 100:.4g}" for n, x in res.mole_fractions), ""],
                ["조성 (질량%)", ", ".join(f"{n} {w * 100:.4g}" for n, w in res.mass_fractions), ""]]
        for key, name, qty in engine.PROPERTIES:
            var, cb, _ = self.out_rows[key]
            if var.get():
                rows.append([name, var.get(), cb.get() if cb is not None else ""])
        for k, v in self._phase_rows():
            rows.append(["상 판정 · " + k, v, ""])
        groups, _ = self._flow_rows()
        if groups:
            rows.append(["유량 입력", f"{self.flow_val.get()}", self.flow_unit.get()])
            for gname, items in groups:
                for label, val in items:
                    rows.append([gname, val, label])
        return rows

    def copy_results(self):
        if not self.result:
            return
        self.clipboard_clear()
        self.clipboard_append("\n".join("\t".join(r) for r in [["물성", "값", "단위"]] + self._table()))
        self._flash("결과를 클립보드에 복사했습니다 (엑셀에 바로 붙여넣기 가능).")

    def save_csv(self):
        if not self.result:
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")],
                                            initialfile="fluid_properties.csv")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["물성", "값", "단위"])
            w.writerows(self._table())
        self._flash(f"저장했습니다: {path}")

    def _flash(self, text):
        self.msg.configure(state="normal")
        self.msg.insert("1.0", "✔ " + text + "\n", "info")
        self.msg.configure(state="disabled")

    # ------------------------------------------------------------------ 상태 저장/복원
    def _load_into_ui(self):
        st = self.cfg
        self.basis.set(st["basis"])
        for name, frac in st["components"][:MAX_COMPONENTS]:
            self._add_row(name, frac)
        if not self.rows:
            self._add_row()
        self.T.set(st["T"])
        self.P.set(st["P"])
        self.T_unit.set(st["T_unit"] if st["T_unit"] in U.labels("temperature") else "°C")
        self.P_unit.set(st["P_unit"] if st["P_unit"] in U.labels("pressure") else "bar(a)")
        self._last_unit = {"temperature": self.T_unit.get(), "pressure": self.P_unit.get()}
        self.digits.set(st["digits"])
        self.preset.set(st["preset"])
        self._sync_unit_combos()
        self.flow_unit.set(st["flow_unit"] if st["flow_unit"] in F.labels() else F.labels()[0])
        self.std_basis.set(STD_BASIS.get(st["std_basis"], STD_BASIS["ideal"]))
        self.pipe_unit.set(st["pipe_unit"] if st["pipe_unit"] in pipe.diameter_labels() else "mm")
        self.pipe_id.set(st["pipe_id"])
        self.flow_val.set(st["flow"])

    def _on_close(self):
        comps = []
        for _, cb, var in self.rows:
            n = cb.fluid_name()
            if n or var.get():
                comps.append([n or "", var.get()])
        st = {
            "basis": self.basis.get(), "components": comps,
            "T": self.T.get(), "T_unit": self.T_unit.get(),
            "P": self.P.get(), "P_unit": self.P_unit.get(),
            "digits": self._digits(),
            "preset": self.preset.get(), "units": self.cfg["units"],
            "flow": self.flow_val.get(), "flow_unit": self.flow_unit.get(),
            "std_basis": self._std_basis_key(),
            "pipe_id": self.pipe_id.get(), "pipe_unit": self.pipe_unit.get(),
        }
        try:
            with open(SETTINGS, "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
