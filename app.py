import os
import sqlite3
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

# ==========================================
# 0. 대시보드 기본 페이지 설정 & 테마 컬러
# ==========================================
st.set_page_config(
    page_title="서울시 독거노인 고립 예방 및 복지 인프라 대시보드",
    page_icon="👵",
    layout="wide",
)

# Clean & Bright 테마 컬러 정의 (동일 계열 다채도 스키마 포함)
COLOR_MAIN_DEEP = "#3A6FA5"     # 노인복지관 / 강조 딥 블루
COLOR_MAIN_PASTEL = "#7FB2E5"   # 경로당 / 일반 파스텔 블루
COLOR_MAIN_LIGHT = "#C2DCF9"    # 노인교실 / 라이트 파스텔 블루
COLOR_GRAY_BG = "#E8ECEF"       # 미강조 자치구 배경 그레이
COLOR_ALERT_RED = "#E26D5C"     # 무연고사망 / 고위험군 강조 레드
COLOR_ALERT_LIGHT = "#FAD2CD"   # 고위험군 면적 채우기용

st.title("👵 서울시 독거노인 정서적 고립 예방 및 복지 인프라 대시보드")
st.markdown(
    """
    본 대시보드는 **노인실태조사 마이크로데이터**와 서울시 자치구별 **무연고 사망자 현황**, **노인복지시설 인프라** 데이터를 통합하여 
    서울시 고령층의 정서적 고립 사각지대를 분석하고 복지 인프라 공급의 다각적 대안을 제안하기 위해 구축되었습니다.
    """
)

# ==========================================
# 1. 데이터베이스 연결 및 데이터 로드 함수
# ==========================================
DB_PATH = "senior.db"


def load_data_from_db():
    """SQLite DB로부터 제공된 SQL 쿼리를 정확히 수행하여 데이터를 로드하는 함수"""
    if not os.path.exists(DB_PATH):
        return None
    
    try:
        conn = sqlite3.connect(DB_PATH)
        
        # [Tab 1 쿼리] 무연고 사망자가 많은 구 순서대로 정렬 (COALESCE 처리 완료)
        query_tab1 = """
        SELECT 
            f.자치구,
            f.시설합계 AS 총_복지시설수,
            f.노인복지관 AS 노인복지관수,
            f.경로당 AS 경로당수,
            f.노인교실 AS 노인교실수,
            COALESCE(SUM(m.사망자수), 0) AS 총_무연고사망자수,
            CASE WHEN SUM(m.사망자수) IS NOT NULL THEN '데이터확보(5개구)' ELSE '일반자치구' END AS 강조분류
        FROM 노인복지시설 f
        LEFT JOIN "서울시 주요 자치구 무연고사망자수" m ON f.자치구 = m.자치구
        GROUP BY f.자치구, f.시설합계, f.노인복지관, f.경로당, f.노인교실
        ORDER BY 총_무연고사망자수 DESC;
        """
        
        # [Tab 2 쿼리] 식사 형태별 및 복지관 이용여부 집계
        query_tab2 = """
        SELECT 
            식사형태,
            노인복지관이용여부,
            경로당이용여부,
            ROUND(AVG(우울증상수), 2) AS 평균_우울증상수,
            ROUND(AVG(CASE WHEN 고독사불안도 IN ('높음', '다소높음') THEN 1.0 ELSE 0.0 END) * 100, 2) AS 고독사_고불안도_비율_백분율,
            COUNT(*) AS 응답자수
        FROM 노인실태조사
        WHERE 식사형태 IS NOT NULL AND 노인복지관이용여부 IS NOT NULL
        GROUP BY 식사형태, 노인복지관이용여부
        ORDER BY 
            CASE 식사형태 
                WHEN '항상혼자' THEN 1 
                WHEN '대체로혼자' THEN 2 
                WHEN '반반' THEN 3 
                WHEN '대체로다른사람과' THEN 4 
                WHEN '항상다른사람과' THEN 5 
            END, 
            노인복지관이용여부 DESC;
        """
        
        # [Tab 3 쿼리] 60세 이상 원시 데이터
        query_tab3 = """
        SELECT 
            나이, 정서지지원수, 우울증상수, 자살사고여부,
            CASE WHEN 자살사고여부 = '예' THEN '고위험군(자살사고있음)' ELSE '일반군' END AS 자살사고_위험분류
        FROM 노인실태조사
        WHERE 나이 >= 60;
        """
        
        query_death_raw = 'SELECT * FROM "서울시 주요 자치구 무연고사망자수"'
        
        data = {
            "tab1": pd.read_sql_query(query_tab1, conn),
            "tab2": pd.read_sql_query(query_tab2, conn),
            "tab3": pd.read_sql_query(query_tab3, conn),
            "death_raw": pd.read_sql_query(query_death_raw, conn)
        }
        conn.close()
        return data
    except Exception as e:
        return None


data_store = load_data_from_db()

# 데이터 파일 누락 시 친절한 안내창 출력 (요청사항 반영)
if data_store is None:
    st.error(
        f"❌ 데이터 파일을 찾을 수 없습니다. 경로를 확인해주세요.\n\n"
        f"💡 **팁:** 대시보드 스크립트와 동일한 위치에 **'{DB_PATH}'** 파일이 정상적으로 존재하는지 확인 부탁드립니다."
    )
    st.stop()

# ==========================================
# 2. 사이드바 인터랙션 필터 (자치구 선택)
# ==========================================
st.sidebar.header("🗺️ 자치구 필터링 시스템")
st.sidebar.markdown(
    "무연고 사망 통계가 확보된 **주요 5개 자치구**를 선택하시면, **[Tab 3]** 화면에 핵심 연령대 메트릭이 유기적으로 연계됩니다."
)

target_districts = ["동대문구", "용산구", "중랑구", "성북구", "은평구"]
selected_district = st.sidebar.selectbox(
    "분석 대상 자치구 선택", options=target_districts, index=0
)

st.sidebar.info(
    f"💡 현재 **[{selected_district}]** 가 선택되었습니다. [Tab 3] 상단의 연령대 위험 메트릭 시스템이 연동됩니다."
)


# ==========================================
# 3. 메인 대시보드 탭 레이아웃 구성
# ==========================================
tab1, tab2, tab3 = st.tabs(
    [
        "📊 [Tab 1] 인프라 공급 vs 사망 수요",
        "🕸️ [Tab 2] 식사 고립과 다중 레이더 분석",
        "🎯 [Tab 3] 관계망 단절 & 심리 위기 매트릭스",
    ]
)

# ------------------------------------------
# [Tab 1] 자치구별 복지 인프라 공급과 무연고 사망 수요 비교
# ------------------------------------------
with tab1:
    st.header("자치구별 노인복지시설 세부 현황과 무연고 사망자수 비교")
    
    df_tab1 = data_store["tab1"]

    # ① 시각화: 세부시설 분할 막대그래프 + 우측 이중 축 꺾은선
    fig1 = make_subplots(specs=[[{"secondary_y": True}]])

    # 세부시설(노인복지관, 경로당, 노인교실)을 동일 블루 계열의 다른 채도로 누적형(stacked) 배치하여 총 시설합계 시각화
    fig1.add_trace(
        go.Bar(
            x=df_tab1["자치구"], y=df_tab1["노인복지관수"],
            name="노인복지관 수", marker_color=COLOR_MAIN_DEEP,
            hovertemplate="%{x} 노인복지관: %{y}개<extra></extra>"
        ), secondary_y=False
    )
    fig1.add_trace(
        go.Bar(
            x=df_tab1["자치구"], y=df_tab1["경로당수"],
            name="경로당 수", marker_color=COLOR_MAIN_PASTEL,
            hovertemplate="%{x} 경로당: %{y}개<extra></extra>"
        ), secondary_y=False
    )
    fig1.add_trace(
        go.Bar(
            x=df_tab1["자치구"], y=df_tab1["노인교실수"],
            name="노인교실 수", marker_color=COLOR_MAIN_LIGHT,
            hovertemplate="%{x} 노인교실: %{y}개<extra></extra>"
        ), secondary_y=False
    )

    # 사망자수가 0보다 큰(데이터가 존재하는) 자치구만 슬라이싱하여 이웃 배치 및 꺾은선 연속성 보장
    df_tab1_line = df_tab1[df_tab1["총_무연고사망자수"] > 0]

    fig1.add_trace(
        go.Scatter(
            x=df_tab1_line["자치구"],
            y=df_tab1_line["총_무연고사망자수"],
            name="무연고 사망자수 (우축)",
            mode="lines+markers",
            line=dict(color=COLOR_ALERT_RED, width=3),
            marker=dict(size=8, symbol="circle"),
            hovertemplate="%{x} 무연고 사망: %{y}명<extra></extra>",
        ),
        secondary_y=True,
    )

    fig1.update_layout(
        title_text="서울시 자치구별 노인복지시설 다채도 세부 공급(막대)과 실제 무연고 사망 수요(선) 불균형 비교",
        barmode="stack",  # 세부시설이 쌓여서 시설합계를 이룸
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        plot_bgcolor="white",
    )

    fig1.update_yaxes(title_text="노인복지시설 세부 항목별 합계 (개)", secondary_y=False)
    fig1.update_yaxes(title_text="총 무연고 사망자 수 (명)", secondary_y=True)

    st.plotly_chart(fig1, use_container_width=True)

    # ② 사용한 전처리/쿼리 로직
    with st.expander("📝 Tab 1 사용 SQL 쿼리 보기"):
        st.code(
            """
SELECT 
    f.자치구,
    f.시설합계 AS 총_복지시설수,
    f.노인복지관 AS 노인복지관수,
    f.경로당 AS 경로당수,
	f.노인교실 AS 노인교실수,
    COALESCE(SUM(m.사망자수), 0) AS 총_무연고사망자수,
    CASE WHEN SUM(m.사망자수) IS NOT NULL THEN '데이터확보(5개구)' ELSE '일반자치구' END AS 강조분류
FROM 노인복지시설 f
LEFT JOIN "서울시 주요 자치구 무연고사망자수" m ON f.자치구 = m.자치구
GROUP BY f.자치구, f.시설합계, f.노인복지관, f.경로당, f.노인교실
ORDER BY 총_무연고사망자수 DESC;
            """, language="sql"
        )

    # ③ 지정된 분석 인사이트 반영
    st.markdown("### 📝 분석 인사이트")
    st.markdown('**"인프라의 결핍이 사회적 고립의 비극으로"**')
    st.info(
        "분석 대상 5개 자치구 중 복지 인프라(시설 수)가 상대적으로 취약한 동대문구, 중랑구, 용산구에서 무연고 사망자 수가 "
        "집중적으로 발생하는 '공급-위험 간의 불균형'을 확인했습니다. 특히 거점 역할을 하는 노인복지관이 1개뿐인 동대문구에서 "
        "가장 많은 322명의 무연고 사망자가 발생하여, 인프라 확충 및 여가 프로그램 연계 중심의 대책이 왜 필요한지 당위성을 입증합니다."
    )


# ------------------------------------------
# [Tab 2] 식사 형태 및 시설 이용에 따른 우울증 영향 분석 (다중 레이더 차트)
# ------------------------------------------
with tab2:
    st.header("식사 고립 형태별 다중 레이더 차트 분석 (복지관 이용 여부 비교)")

    df_tab2 = data_store["tab2"]
    
    # 레이더 차트 폐합(다각형 연결)을 위해 각 그룹별 첫 번째 데이터를 맨 끝에 다시 추가하는 전처리
    categories = ["항상혼자", "대체로혼자", "반반", "대체로다른사람과", "항상다른사람과"]
    
    df_yes = df_tab2[df_tab2["노인복지관이용여부"] == "이용함"].set_index("식사형태").reindex(categories).reset_index()
    df_no = df_tab2[df_tab2["노인복지관이용여부"] == "이용안함"].set_index("식사형태").reindex(categories).reset_index()

    # 다각형 선을 닫아주기 위해 데이터의 첫 값을 리스트 끝에 추가
    radial_values_yes = df_yes["평균_우울증상수"].tolist() + [df_yes["평균_우울증상수"].iloc[0]]
    radial_values_no = df_no["평균_우울증상수"].tolist() + [df_no["평균_우울증상수"].iloc[0]]
    radar_categories = categories + [categories[0]]

    # ① 시각화: Plotly go.Scatterpolar를 사용한 다중 레이더 차트 구현
    fig2 = go.Figure()

    # 복지관 이용 그룹 다각형 (선명한 딥 블루)
    fig2.add_trace(go.Scatterpolar(
        r=radial_values_yes,
        theta=radar_categories,
        fill='toself',
        name='노인복지관 이용함',
        line=dict(color=COLOR_MAIN_DEEP, width=3),
        fillcolor='rgba(58, 111, 165, 0.3)' # 투명도 부여하여 겹침 비교
    ))

    # 복지관 미이용 그룹 다각형 (연한 파스텔 블루)
    fig2.add_trace(go.Scatterpolar(
        r=radial_values_no,
        theta=radar_categories,
        fill='toself',
        name='노인복지관 이용안함',
        line=dict(color=COLOR_MAIN_PASTEL, width=3),
        fillcolor='rgba(127, 178, 229, 0.2)'
    ))

    fig2.update_layout(
        polar=dict(
            radialaxis=dict(
                visible=True,
                range=[0, 6], # 우울증상수 최대 한계 점수
                title=dict(text="평균 우울증상수", font=dict(size=11))
            )
        ),
        title="식사 형태에 따른 평균 우울증상수 레이더 매트릭스 (복지관 이용 집단 간 면적 비교)",
        showlegend=True,
        plot_bgcolor="white"
    )

    st.plotly_chart(fig2, use_container_width=True)

    # ② 사용한 전처리/쿼리 로직
    with st.expander("📝 Tab 2 사용 SQL 쿼리 보기"):
        st.code(
            """
SELECT 
    식사형태,
    노인복지관이용여부,
    경로당이용여부,
    ROUND(AVG(우울증상수), 2) AS 평균_우울증상수,
    ROUND(AVG(CASE WHEN 고독사불안도 IN ('높음', '다소높음') THEN 1.0 ELSE 0.0 END) * 100, 2) AS 고독사_고불안도_비율_백분율,
    COUNT(*) AS 응답자수
FROM 노인실태조사
WHERE 식사형태 IS NOT NULL AND 노인복지관이용여부 IS NOT NULL
GROUP BY 식사형태, 노인복지관이용여부
ORDER BY 
    CASE 식사형태 
        WHEN '항상혼자' THEN 1 
        WHEN '대체로혼자' THEN 2 
        WHEN '반반' THEN 3 
        WHEN '대체로다른사람과' THEN 4 
                WHEN '항상다른사람과' THEN 5 
    END, 
    노인복지관이용여부 DESC;
            """, language="sql"
        )

    # ③ 지정된 분석 인사이트 반영
    st.markdown("### 📝 분석 인사이트")
    st.markdown('**"밥 한 끼의 동행이 바꾸는 노년의 심리"**')
    st.success(
        "분석 결과, 혼자 식사하는 빈도가 높을수록 우울증상수와 고독사 불안도가 정비례하여 상승했습니다. "
        "특히 '항상 혼자' 식사하는 초고위험군은 시설 이용 효과마저 상쇄될 만큼 심각한 고립 상태를 보인 반면, "
        "'반반' 식사하는 경계선 집단은 복지관 이용 시 우울증상이 0.86점에서 0.25점으로 극적으로 감소했습니다.\n\n"
        "따라서 본 대시보드는 어르신의 식사 형태를 기준으로 취약층을 분류하고, 고립 경계선층에게는 복지관 프로그램을, "
        "최취약층에게는 직접적인 식사·정서 매칭 서비스를 제공하는 투트랙(Two-track) 가이드라인을 제안합니다."
    )


# ------------------------------------------
# [Tab 3] 사회적 관계망 단절과 고위험군 자살 사고 연관성 분석
# ------------------------------------------
with tab3:
    st.header(f"사회적 관계망 단절과 고위험군 자살 사고 연관성 분석 ({selected_district} 집중 타겟)")

    # [사이드바 필터 유기적 연동형 st.metric 카드 구현]
    df_death_raw = data_store["death_raw"]
    df_district_death = df_death_raw[df_death_raw["자치구"] == selected_district]
    
    if not df_district_death.empty:
        top_risk_row = df_district_death.loc[df_district_death["사망자수"].idxmax()]
        risk_age_group = top_risk_row["연령대"]
        risk_death_count = top_risk_row["사망자수"]
    else:
        risk_age_group = "60대"
        risk_death_count = 0

    col1, col2 = st.columns(2)
    with col1:
        st.metric(
            label=f"🚨 {selected_district} 무연고 사망 최고 빈발 연령대 (핵심 위험 타겟)",
            value=risk_age_group,
        )
    with col2:
        st.metric(
            label=f"📈 {selected_district} 해당 연령대 내 누적 사망자수", 
            value=f"{risk_death_count} 명"
        )

    df_tab3 = data_store["tab3"]

    # ① 시각화: 고위험군 대비 산점도
    fig3 = px.scatter(
        df_tab3,
        x="정서지지원수",
        y="우울증상수",
        color="자살사고_위험분류",
        title="정서적 지지 관계망 규모에 따른 우울증상수 및 극단 위기 노출도",
        labels={"정서지지원수": "정서적 지지자 수 (명)", "우울증상수": "우울증상수 점수 (0~6점)"},
        color_discrete_map={
            "고위험군(자살사고있음)": COLOR_ALERT_RED,     # 고위험군 붉은색 강조
            "일반군": COLOR_MAIN_PASTEL,               # 일반군 푸른색 파스텔 처리
        },
        opacity=0.75,
    )

    fig3.update_layout(plot_bgcolor="white")
    st.plotly_chart(fig3, use_container_width=True)

    # ② 사용한 전처리/쿼리 로직
    with st.expander("📝 Tab 3 사용 SQL 쿼리 보기"):
        st.code(
            """
SELECT 
    나이, 정서지지원수, 우울증상수, 자살사고여부,
    CASE WHEN 자살사고여부 = '예' THEN '고위험군(자살사고있음)' ELSE '일반군' END AS 자살사고_위험분류
FROM 노인실태조사
WHERE 나이 >= 60;
            """, language="sql"
        )

    # ③ 지정된 분석 인사이트 반영
    st.markdown("### 📝 분석 인사이트")
    st.markdown('**"단절된 관계망의 끝, 극단적 위기의 시그널"**')
    st.error(
        "분석 결과, 속 깊은 고민을 털어놓을 수 있는 '정서적 지지자 수가 1명 미만(0명)'으로 완전히 단절될 때 우울증상 점수가 "
        "한계치(5~6점)에 수렴하며 실제 지난 1년간 자살을 생각해 본 붉은색 고위험군(자살사고 있음) 포인트들이 집중 발생합니다.\n\n"
        "특히 대부분의 자치구에서 무연고 사망 밀도가 가장 높은 60대를 중심으로 이 관계망 붕괴를 예방할 정서 지원망 구축이 시급함을 가리킵니다."
    )