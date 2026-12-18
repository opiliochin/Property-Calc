"""혼합 유체 물성 계산기 — 웹 버전 (Streamlit).

브라우저에서 실행: GitHub Pages의 index.html이 stlite(Pyodide)로 이 파일을 실행한다.
로컬 실행: pip install streamlit coolprop  →  streamlit run streamlit_app.py
계산 엔진(engine·flow·pipe·units)과 표시 로직(report)은 데스크톱 앱(app.py)과 공용.
"""
import csv
import io

import pandas as pd
import streamlit as st

import engine
import flow as F
import pipe
import report as R
import units as U

st.set_page_config(page_title="혼합 유체 물성 계산기", page_icon="🧪", layout="wide")

REPO_URL = "https://github.com/opiliochin/Property-Calc"
QTY_KO = {
    "temperature": "온도", "pressure": "압력", "density": "밀도", "specific_volume": "비체적",
    "specific_heat": "비열·엔트로피", "enthalpy": "엔탈피·내부에너지", "viscosity": "점도",
    "kinematic_viscosity": "동점도", "conductivity": "열전도도", "speed": "음속",
    "molar_mass": "몰질량", "inverse_temperature": "체적팽창계수", "jt": "줄-톰슨 계수",
}
DEFAULT_PRESET = "SI (kJ, bar)"


@st.cache_resource
def catalog():
    cat = engine.fluid_catalog()
    return [d for d, _, _ in cat], {d: n for d, n, _ in cat}, {n: d for d, n, _ in cat}


DISP, NAME_OF, DISP_OF = catalog()
ss = st.session_state

if "comp_df" not in ss:
    ss.comp_df = pd.DataFrame({
        "성분": [DISP_OF["Hydrogen"], DISP_OF["Ammonia"], DISP_OF["Nitrogen"]],
        "분율": [50.0, 20.0, 30.0],
    })
    for q, lab in U.PRESETS[DEFAULT_PRESET].items():
        ss["u_" + q] = lab


def apply_preset():
    for q, lab in U.PRESETS[ss.preset].items():
        ss["u_" + q] = lab


def to_float(text, what):
    try:
        return float(str(text).strip())
    except ValueError:
        raise ValueError(f"{what} '{text}'이(가) 숫자가 아닙니다.")


# ====================================================================== 입력
st.title("혼합 유체 물성 계산기")
st.caption(f"CoolProp {engine.coolprop_version()} · 브라우저 안에서 실행됩니다 (입력값은 서버로 전송되지 않음) · "
           f"[GitHub]({REPO_URL})")

col_comp, col_cond = st.columns([5, 4], gap="large")
with col_comp:
    st.subheader("① 유체 조성")
    basis = st.radio("분율 기준", ["몰분율 (mol)", "질량분율 (mass)"], horizontal=True)
    edited = st.data_editor(
        ss.comp_df, num_rows="dynamic", hide_index=True, use_container_width=True, key="comp_editor",
        column_config={
            "성분": st.column_config.SelectboxColumn("성분 (더블클릭해서 선택)", options=DISP, required=True,
                                                   width="medium"),
            "분율": st.column_config.NumberColumn("분율", min_value=0.0, format="%.6g", width="small"),
        })
    rows = [(c, f) for c, f in zip(edited["성분"], edited["분율"]) if isinstance(c, str) and c]
    total = sum(float(f) for _, f in rows if pd.notna(f))
    st.caption(f"성분 {len(rows)}/{engine.MAX_COMPONENTS}  ·  합계 {total:g} (1 또는 100이 아니면 자동 정규화)  ·  "
               "표 아래 + 로 행 추가, 행 선택 후 휴지통으로 삭제")
    if len(rows) > engine.MAX_COMPONENTS:
        st.error(f"성분은 최대 {engine.MAX_COMPONENTS}개까지입니다.")

with col_cond:
    st.subheader("② 조건")
    c1, c2 = st.columns([3, 2])
    T_txt = c1.text_input("온도", "25")
    T_unit = c2.selectbox("온도 단위", U.labels("temperature"))
    c1, c2 = st.columns([3, 2])
    P_txt = c1.text_input("압력", "10")
    P_unit = c2.selectbox("압력 단위", U.labels("pressure"))
    st.caption("(a)=절대압, (g)=게이지압 (대기압 101.325 kPa 기준)")

    st.subheader("③ 유량 · 배관 (선택)")
    c1, c2 = st.columns([3, 2])
    flow_txt = c1.text_input("유량", "1000")
    flow_unit = c2.selectbox("유량 단위", F.labels(), index=F.labels().index("Nm³/h (0°C)"))
    std_label = st.selectbox("표준상태 기준", list(R.STD_BASIS.values()))
    std_key = next(k for k, v in R.STD_BASIS.items() if v == std_label)
    c1, c2 = st.columns([3, 2])
    pipe_txt = c1.text_input("배관 내경", "", placeholder="예: 100")
    pipe_unit = c2.selectbox("내경 단위", pipe.diameter_labels())

run = st.button("계산", type="primary", use_container_width=True)

# 단위 설정 (사이드바)
sb = st.sidebar
sb.header("④ 표시 단위")
sb.selectbox("단위 프리셋", list(U.PRESETS), index=list(U.PRESETS).index(DEFAULT_PRESET),
             key="preset", on_change=apply_preset)
with sb.expander("물리량별 단위 직접 선택"):
    for q, ko in QTY_KO.items():
        st.selectbox(ko, U.labels(q), key="u_" + q)
digits = sb.slider("유효숫자", 3, 10, 6)
sb.caption("단위를 바꾸면 다시 계산하지 않고 결과만 환산합니다.")

# ====================================================================== 계산
if run:
    try:
        if len(rows) > engine.MAX_COMPONENTS:
            raise ValueError(f"성분은 최대 {engine.MAX_COMPONENTS}개까지입니다.")
        comps = []
        for disp, frac in rows:
            if pd.isna(frac):
                raise ValueError(f"'{disp}'의 분율을 입력하세요.")
            comps.append((NAME_OF[disp], float(frac)))
        T = U.get("temperature", T_unit).to_si(to_float(T_txt, "온도"))
        P = U.get("pressure", P_unit).to_si(to_float(P_txt, "압력"))
        with st.spinner("계산 중… (브라우저 안에서 계산하므로 수 초 걸릴 수 있습니다)"):
            res = engine.compute(comps, "mass" if basis.startswith("질량") else "mole", T, P)
        res.T, res.P = T, P
        ss.res, ss.err = res, None
        ss.cond = (f"T = {T_txt} {T_unit}", f"P = {P_txt} {P_unit}")
        ss.ref = None
    except Exception as e:
        ss.res, ss.err = None, str(e)

# ====================================================================== 결과
st.divider()

if ss.get("err"):
    st.error(ss.err)
res = ss.get("res")
if res is None:
    st.info("조성·조건을 입력하고 **계산**을 누르세요.")
    st.stop()

fm = R.Formatter({q: ss["u_" + q] for q in QTY_KO}, digits)
if ss.get("ref") is None or ss.ref.res is not res or ss.ref.std_key != std_key:
    ss.ref = R.RefDensity(res, std_key)
ref = ss.ref

st.caption("조건: " + ",  ".join(ss.cond) + f"   ({res.T:.2f} K, {res.P / 1e5:.5g} bar(a))")
summary = R.phase_summary(res, fm)
if summary:
    color = R.PHASE_COLOR[res.phase_info["verdict"]]
    st.markdown(f"<div style='background:{color};color:white;padding:8px 14px;border-radius:6px;"
                f"font-weight:600;font-size:1.05rem'>{summary}</div>", unsafe_allow_html=True)

for e in R.error_messages(res):
    st.error(e)
for w in res.warnings:
    st.warning(w)
for n in getattr(res, "infos", []):
    st.caption("ℹ️ " + n)

groups, flow_note = R.flow_groups(res, flow_txt, flow_unit, ref, fm, pipe_txt, pipe_unit)
t1, t2, t3, t4 = st.tabs(["물성 결과", "상 판정 (기액)", "유량·유속", "조성 환산"])

with t1:
    st.dataframe(pd.DataFrame(R.property_rows(res, fm), columns=["물성", "값", "단위"]),
                 hide_index=True, use_container_width=True, height=36 * 23)
    st.caption(R.HS_NOTE + " 표시 단위는 왼쪽 사이드바(④)에서 바꿀 수 있습니다.")

with t2:
    st.dataframe(pd.DataFrame(R.phase_rows(res, fm), columns=["항목", "값"]),
                 hide_index=True, use_container_width=True)
    vle = R.vle_rows(res)
    if vle:
        st.markdown("**2상 기액 조성 (몰 %)**")
        st.dataframe(pd.DataFrame(vle, columns=["성분", "전체", "액상", "기상"]),
                     hide_index=True, use_container_width=True)
    for n in R.phase_notes(res):
        st.caption("• " + n)

with t3:
    if groups is None:
        st.info(flow_note)
    else:
        info, notes = R.flow_info(res, flow_txt, flow_unit, groups, ref, fm)
        st.markdown(info)
        for n in notes:
            st.caption("• " + n)
        for gname, items in groups:
            st.markdown(f"**{gname}**")
            df = pd.DataFrame(items, columns=["단위 / 항목", "값"])
            st.dataframe(df, hide_index=True, use_container_width=True)

with t4:
    st.dataframe(pd.DataFrame(
        [(n, f"{x * 100:.4f}", f"{w * 100:.4f}") for (n, x), (_, w) in zip(res.mole_fractions, res.mass_fractions)],
        columns=["성분", "몰 %", "질량 %"]), hide_index=True, use_container_width=True)

buf = io.StringIO()
w = csv.writer(buf)
w.writerow(["물성", "값", "단위"])
w.writerows(R.export_rows(res, fm, *ss.cond, flow_txt, flow_unit, groups))
st.download_button("결과 CSV 내려받기", buf.getvalue().encode("utf-8-sig"),
                   file_name="fluid_properties.csv", mime="text/csv")
