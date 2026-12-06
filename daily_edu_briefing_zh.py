"""
韩国教育新闻每日简报（简体中文自动翻译版）
- 无需外部 API Key 或第三方依赖，仅使用 Python 标准库即可直接运行。
- 每日自动采集韩国教育部、4大核心领域（教育财政/教育法规/教育行政综合/高等教育）及17个市·道教育厅的最新新闻。
- 先基于研究所韩语停用词/同义词/指定词词典完成精准关键词提取与网络聚类分析，
  再将新闻标题、核心关键词及页面界面全部自动翻译为简体中文（并在标题下方附韩语原文以供对照）。

运行方式:
  python daily_edu_briefing_zh.py
  python daily_edu_briefing_zh.py --days 2 --no-open
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import html
import json
import math
import os
import random
import re
import shutil
import ssl
import sys
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import combinations

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

# 4大核心领域（韩语检索词 -> 简体中文展示名）
CORE_CATEGORIES = [
    ("교육재정", "教育财政", "지방교육재정교부금 OR 교육재정 OR 교육예산 OR 특별교부금 OR 사학재정"),
    ("교육법", "教育法规", "초중등교육법 OR 고등교육법 OR 지방교육자치법 OR 교육조례 OR 교육법령"),
    ("교육행정일반", "教育行政综合", "교육행정 OR 시도교육청 조직 OR 교원정원 OR 교육자치 OR 학교업무경감"),
    ("고등교육", "高等教育", "고등교육 OR 지방대학 OR 글로컬대학 OR RISE 대학 OR 대학구조개혁"),
]

# 17个市·道教育厅（韩语检索名 -> 简体中文官方译名）
SIDO_OFFICES = [
    ("서울특별시교육청", "首尔特别市教育厅"),
    ("부산광역시교육청", "釜山广域市教育厅"),
    ("대구광역시교육청", "大邱广域市教育厅"),
    ("인천광역시교육청", "仁川广域市教育厅"),
    ("광주광역시교육청", "光州广域市教育厅"),
    ("대전광역시교육청", "大田广域市教育厅"),
    ("울산광역시교육청", "蔚山广域市教育厅"),
    ("세종특별자치시교육청", "世宗特别自治市教育厅"),
    ("경기도교육청", "京畿道教育厅"),
    ("강원특별자치도교육청", "江原特别自治道教育厅"),
    ("충청북도교육청", "忠清北道教育厅"),
    ("충청남도교육청", "忠清南道教育厅"),
    ("전북특별자치도교육청", "全北特别自治道教育厅"),
    ("전라남도교육청", "全罗南道教育厅"),
    ("경상북도교육청", "庆尚北道教育厅"),
    ("경상남도교육청", "庆尚南道教育厅"),
    ("제주특별자치도교육청", "济州特别自治道教育厅"),
]

# 韩国教育行政核心专业术语固定中译表（保证词云与网络聚类专业准确）
TERM_KO_TO_ZH = {
    "교원": "教师",
    "학생": "学生",
    "(학)부모": "家长",
    "예산": "预算",
    "지방교육재정교부금": "地方教育财政交付金",
    "특별교부금": "特别交付金",
    "교육비특별회계": "教育费特别会计",
    "고등평생교육지원특별회계": "高教终身教育特别会计",
    "미래대응기금": "未来应对基金",
    "AI디지털교과서": "AI数字教科书",
    "고교학점제": "高中学分制",
    "늘봄학교": "暖春学校",
    "유보통합": "幼托一体化",
    "교육발전특구": "教育发展特区",
    "학령인구": "学龄人口",
    "적정규모학교": "适度规模学校",
    "과밀학급": "大班额",
    "행정업무경감": "行政减负",
    "경감": "减负",
    "지방자치단체": "地方政府",
    "협력": "合作",
    "법령": "法规",
    "법령개정": "修法",
    "초중등교육법": "中小学教育法",
    "고등교육법": "高等教育法",
    "지방교육자치법": "地方教育自治法",
    "교원지위법": "教师地位法",
    "사립학교법": "私立学校法",
    "학교용지특례법": "学校用地特例法",
    "대학구조개선법": "大学结构改善法",
    "대학(원)": "高校",
    "지방대학": "地方高校",
    "거점국립대": "重点国立大学",
    "글로컬대학": "全球本地化大学",
    "폐교대학": "停办高校",
    "교원정원": "教师编制",
    "조직·인력": "组织与人力",
    "조직분석·진단": "组织分析诊断",
    "지방공무원": "地方公务员",
    "교육공무직원": "教育公务职员",
    "기초학력": "基础学力",
    "등록금": "学费",
    "국가장학금": "国家奖学金",
    "사교육(비)": "课外补习",
    "공교육": "公办教育",
    "사학": "民办教育",
    "거버넌스": "治理体系",
    "감소": "减少",
    "해소": "缓解",
    "육성": "培育",
    "개편": "重组",
    "편성": "编制",
    "연수": "培训",
    "안착": "落地",
    "평가": "评估",
    "효율화": "提质增效",
    "디지털": "数字化",
    "빅데이터": "大数据",
    "인공지능": "AI",
    "AI": "AI",
    "RISE": "RISE",
    "교육부 블로그": "韩国教育部博客",
    "뉴스": "新闻",
}

MAJOR_MEDIA = {
    "조선일보", "중앙일보", "동아일보", "한겨레", "경향신문", "한국일보", "국민일보",
    "세계일보", "서울신문", "매일경제", "한국경제", "서울경제", "머니투데이", "이데일리",
    "이투데이", "연합뉴스", "뉴시스", "뉴스1", "KBS", "MBC", "SBS", "YTN", "EBS",
    "한국대학신문", "교수신문", "한국교육신문", "에듀프레스", "교육언론창", "전자신문",
}

EXCLUDE_NEWS_KEYWORDS = ["부고", "인사", "포토", "날씨", "운세", "주식", "코인", "분양"]

DEFAULT_STOPWORDS = set(["가운데", "가칭", "각종", "간", "감", "강남", "강남형", "강릉", "강북", "강서", "강원", "강원도", "강원특별자치도", "강원형", "강조", "강화", "개", "개선", "개최", "결과", "경", "경기", "경기도", "경남", "경북", "경상남도", "경상북도", "계획", "고", "곳", "공", "공유", "공주", "과제", "관", "관계", "관계자", "관련", "광역시", "광주", "광주광역시", "광주시", "교육", "교육부", "교육지원청", "교육청", "구축", "국", "굿", "궤", "그동안", "근", "급", "기관", "기대", "기반", "기자", "기준", "김정은", "김제중", "나주", "날", "남", "남부", "내년", "내용", "년", "년도", "노", "논란", "논의", "농", "눈길", "뉴스", "단독", "단체", "담당", "담당자", "당", "당부", "대구", "대구광역시", "대구시", "대덕", "대상", "대신", "대응", "대전", "대전광역시", "대전시", "대체", "대한", "대해", "도롱", "도모", "도입", "돌입", "동부", "된다", "득", "듬", "등", "등등", "따라", "따른", "때", "뚝", "뜻", "램", "량", "력", "렴", "롬", "료", "룸", "리터", "링단", "마련", "마식", "만교", "만전", "말", "맘", "맛", "망", "맞춤", "맞춤형", "맹동면", "모색", "모집", "목", "목적", "문", "미만", "바탕", "박차", "밖", "발표", "방", "방식", "방안", "방향", "변화", "보도", "본격", "본청", "부산", "부산광역시", "부산시", "부서", "북", "북부", "브리핑", "비롯", "사례", "사업", "산성동", "상정", "서남", "서부", "서울", "서울시", "서울특별시", "선도", "선정", "성", "성과", "세종", "세종시", "세종특별자치시", "소", "소속기관", "속", "속도", "속보", "송정", "수", "순천", "슬기", "시·도교육청", "시도", "시도교육청", "시스템", "신", "신설", "신청", "실", "실시", "안", "안내", "안팎", "앞", "앞으로", "양", "없는", "여부", "연계", "연장", "영", "예정", "오늘", "오송", "올해", "완료", "요구", "욕", "우려", "우수", "운영", "울산", "울산광역시", "울산시", "원", "위원회", "위주", "위한", "위해", "유", "육청", "의견", "이때", "이번", "이상", "이외", "이제", "이하", "이후", "인천", "인천광역시", "인천시", "일환", "임", "입", "있는", "자료", "잠", "저마다", "적", "적극", "전국", "전남", "전라남도", "전라북도", "전략", "전망", "전북", "전북특별자치도", "점검", "접수", "정책", "제고", "제도", "제주", "제주도", "제주시", "제주특별자치도", "조치", "종합", "주", "주목", "주요", "중", "중심", "증", "지", "지난", "지역", "지원", "지적", "직속기관", "진행", "집", "참", "처리", "청", "체계", "초", "초과", "촉구", "총력", "최대", "최대한", "최소", "추이", "추진", "충남", "충북", "충주", "충청남도", "충청북도", "취", "측면", "층", "캠페인", "키", "탐", "테", "토", "톡", "톤", "통영", "통한", "통해", "트", "특별시", "특정", "평균", "평택", "포천", "풀", "프로그램", "프로젝트", "하는", "학", "학교", "학년도", "한다", "함께", "해당", "했다", "향후", "현장", "현황", "협", "협회", "홀", "화명", "화제", "확대", "확산", "활성", "활성화", "회", "후", "후속"])
DEFAULT_SYNONYM_MAP = {"가르침": "교수", "가족": "가정", "가치관": "가치", "감성": "감수성", "개개인": "개인", "건물": "건축(물)", "건축물": "건축(물)", "건축": "건축(물)", "계획서": "계획", "플랫": "계획", "고교": "고등학교", "고등": "고등학교", "공감대": "공감", "공공선": "공공", "공문": "공문서", "공부": "학업", "스터디": "학업", "공직자": "공직", "과다": "과대", "관계자": "관계", "관리": "관리(자)", "관리자": "관리(자)", "관리사": "관리(자)", "교사": "교원", "선생": "교원", "스승": "교원", "교육법": "법령", "시군구": "시·군·구", "근로": "근무", "근무지": "근무", "글로컬": "글로컬대학", "세계": "글로벌", "외교": "글로벌", "지구촌": "글로벌", "급식비": "급식", "민관학": "민·관·학", "민관": "민·관·학", "민·관": "민·관·학", "산·관·학": "민·관·학", "기록물": "기록", "기록부": "기록", "기본급": "기본", "기부자": "기부", "기쁨": "즐거움", "기획단": "기획", "나라": "국가", "모국": "국가", "내실": "내실화", "냉동": "냉난방", "다각": "다각화", "다양": "다양성", "다자녀": "자녀", "담당관": "담당", "담당자": "담당", "대상자": "대상", "대응력": "대응", "대입": "대학입시", "대국민": "국민", "한국인": "국민", "대중": "국민", "대처": "대책", "대한": "대한민국", "시민": "시민/도민", "도민": "시민/도민", "지역민": "주민", "세계시민": "민주시민", "독서인": "독서", "동호회": "동아리", "등교": "등·하교", "하교": "등·하교", "하굣길": "등·하교", "리더": "리더(십)", "리더십": "리더(십)", "지도자": "리더(십)", "부서장": "리더(십)", "마을방": "마을", "만족도": "만족", "맞춤": "맞춤(형)", "맞춤식": "맞춤(형)", "맞춤형": "맞춤(형)", "모니터": "모니터링", "목표": "목적", "문·예·체교육": "문·예·체", "문예체": "문·예·체", "문예": "문·예·체", "체교": "문·예·체", "문제점": "문제", "문해": "문해력", "미래상": "미래", "미래인": "미래", "미래형": "미래", "민원실": "민원", "밀접": "밀집", "발현": "발표", "부모": "(학)부모", "엄마": "(학)부모", "어머니": "(학)부모", "아버지": "(학)부모", "아빠": "(학)부모", "학부모": "(학)부모", "비상": "비전", "사고력": "사고(력)", "사고": "사고(력)", "사교육": "사교육(비)", "사교육비": "사교육(비)", "학원": "사교육(비)", "교습소": "사교육(비)", "산업체": "산업", "상반기": "상·하반기", "하반기": "상·하반기", "상상력": "상상", "선진": "선진화", "선진국": "해외", "성장기": "성장", "스쿨": "학교", "이학교": "학교", "스페이스": "공간", "시설물": "시설", "시행령": "법령", "법제": "법령", "조례": "법령", "법률": "법령", "신나고": "신나는", "신나": "신나는", "신뢰도": "신뢰", "실효": "실효성", "아동": "학생", "아이": "학생", "어린이": "학생", "여학생": "학생", "초등학생": "학생", "안전망": "안전", "예산제": "예산", "운영비": "예산", "본예산": "예산", "오프라인": "온·오프라인", "온라인": "온·오프라인", "이바": "이바지", "입학": "입학생", "자발": "자발성", "자발적": "자발성", "자주": "자발성", "자주적": "자발성", "자기주도": "자발성", "잠재": "잠재력", "적응력": "적응", "제품": "물품", "조정관": "조정", "졸업앨범": "졸업", "졸업장": "졸업", "주인공": "주인", "준비물": "준비", "중등": "중학교", "초등": "초등학교", "창의": "창의성", "창의력": "창의성", "창작": "창의성", "창조": "창의성", "창의적": "창의성", "책무": "책임(감)", "책임": "책임(감)", "책임감": "책임(감)", "출발선": "출발", "출발점": "출발", "취약점": "취약", "측정기": "측정", "치료비": "치료", "클리닉": "치료", "탐구력": "탐구", "토론": "토론·토의", "토의": "토론·토의", "페스티벌": "축제", "편화": "평화", "피드백": "환류", "학교장": "교장", "학기제": "자유학기제(학년제)", "학년제": "자유학기제(학년제)", "자유학기제": "자유학기제(학년제)", "자유학년제": "자유학기제(학년제)", "해외": "국외", "행복감": "행복", "협업": "협력", "조력자": "협력", "협의": "협의(회)", "협의회": "협의(회)", "간담회": "협의(회)", "양극": "양극화", "고령": "고령화", "다목": "다목적", "디지": "디지로그", "오디세": "오디세이", "피동": "피동적", "학점제": "고교학점제", "노동관계": "노사협", "노동조합": "노사협", "노사": "노사협", "서울교육": "교육", "국립": "국·공립", "공립": "국·공립", "국공립": "국·공립", "활성": "활성화", "각지": "개인", "감사관": "감사", "고위직": "고위", "교재": "교과서(교구)", "교과서": "교과서(교구)", "교구": "교과서(교구)", "교류단": "교류", "교사제": "1수업2교사제", "구매제": "구매", "구입": "구매", "다변": "다변화", "대학": "대학(원)", "대학원": "대학(원)", "대학교": "대학(원)", "드림": "꿈", "로컬": "지역", "마인드": "마음", "매뉴얼": "지침", "발표회": "발표", "변경": "변화", "변동": "변화", "변형": "변화", "변환": "변화", "보호관": "보호구역", "부담감": "부담", "부조": "부조리", "솔루션": "해결", "해결력": "해결", "식문화": "식생활", "실생활": "생활", "실습실": "실습", "에듀": "교육", "역사관": "역사", "영역": "분야", "예술제": "예술", "운동": "체육", "운동장": "체육관", "제작소": "제작", "직업기초능력평가": "NCS", "NCS국가직무능력표준": "NCS", "직업인": "직원", "직업훈련": "진로", "참가": "참여", "책날개": "책", "클래스": "수업", "학구": "학구제", "학내": "교내", "혁신지": "혁신지구", "활동비": "활동", "SW": "소프트웨어(SW)", "소프트웨어": "소프트웨어(SW)", "WEE": "위(WEE)", "자아실현": "자아존중감", "개인위생": "위생", "경쟁": "경쟁(력)", "경쟁력": "경쟁(력)", "경쟁시험": "경쟁", "지자체": "지방자치단체", "스톱": "원스톱", "원 스트라이크 아웃": "원스트라이크아웃", "원스트라이크 아웃": "원스트라이크아웃", "읍면": "읍·면", "초·중": "초·중·고", "중·고": "초·중·고", "중고": "초·중·고", "초중": "초·중·고", "초중고": "초·중·고", "빅 데이터": "빅데이터", "학교급": "학교(급)", "경찰관": "경찰", "일반계고": "일반고", "일반계고등학교": "일반고", "일반계 고등학교": "일반고", "일반계고교": "일반고", "일반고등학교": "일반고", "직업계고": "특성화고·마이스터고", "직업계고등학교": "특성화고·마이스터고", "직업계 고등학교": "특성화고·마이스터고", "특성화고등학교": "특성화고·마이스터고", "특성화 고등학교": "특성화고·마이스터고", "마이스터": "특성화고·마이스터고", "전문계고교": "전문계고", "공사립": "공·사립", "사립고등학교": "사립고", "냉난방": "냉·난방", "냉난": "냉·난방", "네트 워크": "네트워크", "농산": "농어촌", "농산어촌": "농어촌", "도농": "농어촌", "농산물": "농수산", "농촌": "농어촌", "농가": "농어촌", "어촌": "농어촌", "동수": "농수산", "농축산물": "농수산", "도시": "도시(심)", "도심": "도시(심)", "도심지": "도시(심)", "도심형": "도시(심)", "동북아": "동북아시아", "멘토": "멘토링", "사이언스": "과학", "사학재단": "사학", "생태환경": "생태계", "선호도": "선호", "성폭력": "성범죄", "성매매": "성범죄", "성추행": "성범죄", "성희롱": "성범죄", "수영": "수영(장)", "수영장": "수영(장)", "스포츠": "체육", "아침 식사": "아침밥", "알바": "아르바이트", "어르신": "어른", "연구원": "연구원(소)", "연구소": "연구원(소)", "예술인": "예술가", "옐로우": "옐로", "청렴": "청렴(도)", "청렴도": "청렴(도)", "캠핑": "캠프", "코치": "코칭", "프린팅": "프린터", "학년도": "학년", "협동조합": "협동(력)", "불안감": "불안(감)", "공무": "교육공무직원", "테크": "에듀테크", "러시": "리터러시", "인공지능": "AI", "교부금": "지방교육재정교부금", "교육재정교부금": "지방교육재정교부금", "디지털교과서": "AI디지털교과서", "AIDT": "AI디지털교과서", "라이즈": "RISE", "적정규모": "적정규모학교", "작은학교": "적정규모학교", "교육예산안": "예산", "교육예산": "예산", "예산안": "예산", "특별회계": "교육비특별회계", "개정안": "법령개정", "개정": "법령개정", "교육조례": "법령", "업무경감": "행정업무경감", "행정업무": "행정업무경감", "인력": "조직·인력", "조직": "조직·인력", "조직분석": "조직분석·진단", "지방대": "지방대학", "지역대학": "지방대학"}
DEFAULT_SPECIFIED_TERMS = ["고등평생교육지원특별회계", "NCS국가직무능력표준", "자유학기제(학년제)", "지방교육재정교부금", "직업기초능력평가", "AI디지털교과서", "지역교육현안사업", "학교통합지원센터", "대학구조개선법", "학교용지특례법", "일반계고등학교", "학교시설복합화", "문·예·체교육", "교육비특별회계", "지방교육자치법", "교육재정교부금", "유·초·중·고", "다혼디배움학교", "직업계고등학교", "특성화고등학교", "디지털교과서", "지방자치단체", "미래대응기금", "마음보듬셈터", "적정규모학교", "초중등교육법", "일반고등학교", "사립고등학교", "교육발전특구", "교육공무직원", "행정업무경감", "기초자치단체", "오디세이학교", "대입지원관", "자아존중감", "일반계고교", "교원지위법", "전문계고교", "자유학년제", "학업성취도", "농수산계고", "사립학교법", "학교(급)", "국가장학금", "가중학생수", "산·관·학", "공동학구제", "초·중·고", "학교운영비", "교육예산안", "고등교육법", "고교학점제", "글로컬대학", "자유학기제", "소프트웨어", "체·덕·지", "민·관·학", "거점국립대", "정책총량제", "지방공무원", "특별교부금", "진로교육원", "북스타트", "생활지도", "의사소통", "늘봄학교", "실업계고", "사교육비", "노동관계", "폐교대학", "직업계고", "민주시민", "미세먼지", "평화통일", "문화유산", "마이스터", "교육과정", "수행평가", "수학여행", "스페이스", "전문계고", "개인위생", "기초학력", "대학입시", "적정규모", "교원정원", "지역대학", "인공지능", "행정업무", "경쟁시험", "사학재단", "조직분석", "유보통합", "초등학생", "일반계고", "수석교사", "오디세이", "지방대학", "부정부패", "오프라인", "협동조합", "졸업앨범", "무상교육", "고등학교", "평화교육", "민주주의", "공·사립", "교육실습", "초등학교", "자기주도", "특성화고", "세계시민", "페스티벌", "빅데이터", "무상급식", "사학재정", "리모델링", "혁신지구", "업무경감", "사제동행", "생태환경", "교육조례", "교육예산", "효(孝)", "서울교육", "아디다스", "노동조합", "사이언스", "탈북학생", "농산어촌", "특별회계", "기회균등", "자아실현", "공업계고", "과밀학급", "AIDT", "농축산물", "직업훈련", "교원교육", "사각지대", "인문계고", "웹사이트", "학령인구", "작은학교", "스터디", "경찰관", "성추행", "어머니", "건축물", "공립고", "도서관", "출발점", "선진국", "독서인", "학년도", "고령화", "졸업장", "대학원", "탐구력", "경쟁력", "연구원", "선진화", "등록금", "시행령", "옐로우", "본예산", "동호회", "출발선", "만족도", "어르신", "성희롱", "대국민", "구매제", "일반고", "공사립", "초중고", "아버지", "실생활", "적응력", "민관학", "기획단", "학교급", "글로컬", "지도자", "문제점", "성매매", "감성적", "신나는", "라이즈", "여학생", "학점제", "방과후", "동북아", "부서장", "안전망", "코티칭", "다자녀", "해결력", "맞춤형", "고위직", "스포츠", "창의적", "학년제", "어린이", "중·고", "예산안", "조정관", "식문화", "초·중", "대학교", "준비물", "성장기", "기록부", "하반기", "지구촌", "보호관", "효능감", "농어촌", "교육법", "공교육", "글로벌", "신나고", "미래인", "양극화", "미래상", "교사제", "교육비", "개정안", "관계자", "공직자", "선호도", "수영장", "제작소", "협의회", "활동비", "자신감", "기본급", "민·관", "가치관", "잠재력", "사립고", "프린팅", "피동적", "불안감", "시설물", "생동감", "문예체", "치료비", "신뢰도", "간담회", "부담감", "담당관", "예술인", "리더십", "산업체", "다목적", "자주적", "도심지", "WEE", "사고력", "급식비", "원스톱", "학기제", "관리사", "연대감", "이학교", "담당자", "한국인", "내실화", "과학실", "예술제", "솔루션", "클리닉", "창의력", "주인공", "마을방", "교과서", "역사관", "부르미", "직업인", "교습소", "민원실", "운영비", "맞춤식", "설명회", "공공선", "실습실", "교육원", "미래형", "감사관", "다양성", "기록물", "지방대", "감수성", "관리자", "클래스", "학부모", "상상력", "자발적", "알리미", "취약점", "모니터", "지자체", "성폭력", "도심형", "마인드", "자발성", "오디세", "근무지", "연구소", "공감대", "청렴도", "매뉴얼", "측정기", "혁신지", "대상자", "농산물", "운동장", "교육감", "학교장", "대응력", "온라인", "냉난방", "계획서", "하굣길", "교부금", "조력자", "상반기", "피드백", "기부자", "시군구", "국공립", "가르침", "개개인", "책임감", "중학교", "예산제", "행복감", "공영형", "교류단", "발표회", "다각화", "책날개", "사교육", "이바지", "지역민", "청소년", "감성", "체감", "감동", "전면", "학년", "목표", "한글", "경감", "분권", "돌봄", "감독", "대학", "노사", "공감", "고용", "기회", "사고", "급식", "발달", "고장", "가치", "상당", "과목", "남북", "학급", "보듬", "감축", "북구", "전인", "무상", "감사", "갑질"]

JOSA_SUFFIXES = (
    "에서는", "으로는", "에게는", "에서도", "으로도", "부터는", "까지는",
    "에서", "으로", "에게", "까지", "부터", "처럼", "보다", "하고", "하며",
    "은", "는", "이", "가", "을", "를", "의", "에", "로", "와", "과", "도", "만",
)

OFFICE_PATTERN = re.compile(r"(교육청|특별시|광역시|특별자치도|특별자치시|교육지원청)$")

CLUSTER_PALETTE = [
    ("#1d4ed8", "#dbeafe"),
    ("#0f766e", "#ccfbf1"),
    ("#b45309", "#fef3c7"),
    ("#7e22ce", "#f3e8ff"),
    ("#be123c", "#ffe4e6"),
    ("#334155", "#e2e8f0"),
]


def load_dictionaries(base_dir: str):
    stopwords = set(DEFAULT_STOPWORDS)
    syn_map = dict(DEFAULT_SYNONYM_MAP)
    specified = list(DEFAULT_SPECIFIED_TERMS)

    sw_file = os.path.join(base_dir, "custom_stopwords.txt")
    if os.path.exists(sw_file):
        with open(sw_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    stopwords.add(line)

    syn_file = os.path.join(base_dir, "custom_synonyms.txt")
    if os.path.exists(syn_file):
        with open(syn_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "," not in line:
                    continue
                parts = [p.strip() for p in line.split(",") if p.strip()]
                if len(parts) >= 2:
                    canon = parts[0]
                    for alias in parts[1:]:
                        if len(alias) >= 2 and alias != canon:
                            syn_map[alias] = canon
                            if len(alias) >= 3 and alias not in specified:
                                specified.append(alias)

    specified = sorted(set(specified), key=len, reverse=True)
    return stopwords, syn_map, specified


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def parse_pubdate(raw: str):
    if not raw:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(raw)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(dt.timezone(dt.timedelta(hours=9))).replace(tzinfo=None)
        return parsed
    except Exception:
        return None


def fetch_url(url: str, timeout: int = 12):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except Exception:
        try:
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                return resp.read()
        except Exception:
            return None


def translate_ko_to_zh(text: str) -> str:
    """将韩语文本翻译为简体中文（优先命中专业词典，其余调用免费轻量接口）"""
    if not text:
        return ""
    if text in TERM_KO_TO_ZH:
        return TERM_KO_TO_ZH[text]
    if text.isascii():
        return text
    try:
        q = urllib.parse.quote(text)
        url = (
            "https://translate.googleapis.com/translate_a/single"
            f"?client=gtx&sl=ko&tl=zh-CN&dt=t&q={q}"
        )
        raw = fetch_url(url, timeout=8)
        if not raw:
            return text
        data = json.loads(raw.decode("utf-8"))
        translated = "".join(seg[0] for seg in data[0] if seg and seg[0])
        return clean_text(translated) or text
    except Exception:
        return text


def batch_translate_texts(texts: list[str], max_workers: int = 8) -> dict[str, str]:
    """去重后并发翻译，显著提升速度并避免重复请求"""
    unique_texts = [t for t in dict.fromkeys(texts) if t]
    result = {}
    need_api = []
    for t in unique_texts:
        if t in TERM_KO_TO_ZH:
            result[t] = TERM_KO_TO_ZH[t]
        elif t.isascii():
            result[t] = t
        else:
            need_api.append(t)

    if need_api:
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            fmap = {ex.submit(translate_ko_to_zh, t): t for t in need_api}
            for fut in as_completed(fmap):
                orig = fmap[fut]
                result[orig] = fut.result()
    return result


def fetch_google_news_rss(query: str, days: int = 2, limit: int = 10):
    q = f"{query} when:{days}d"
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(q)}&hl=ko&gl=KR&ceid=KR:ko"
    raw = fetch_url(url)
    if not raw:
        return []

    items = []
    seen_titles = set()
    try:
        root = ET.fromstring(raw)
        for rank, item in enumerate(root.findall(".//item")):
            full_title = clean_text(item.findtext("title", ""))
            source = clean_text(item.findtext("source", ""))
            title = full_title.rsplit(" - ", 1)[0] if " - " in full_title else full_title
            link = clean_text(item.findtext("link", ""))
            pub_dt = parse_pubdate(item.findtext("pubDate", ""))

            if not title or any(bad in title for bad in EXCLUDE_NEWS_KEYWORDS):
                continue

            norm_key = re.sub(r"[^가-힣a-zA-Z0-9]", "", title)[:18]
            if norm_key in seen_titles:
                continue
            seen_titles.add(norm_key)

            score = (100 - rank) + (15 if source in MAJOR_MEDIA else 0)
            items.append({
                "title": title,
                "title_zh": title,
                "source": source or "뉴스",
                "link": link,
                "date": pub_dt.strftime("%m.%d %H:%M") if pub_dt else "",
                "score": score,
            })
    except Exception:
        return []

    items.sort(key=lambda x: x["score"], reverse=True)
    return items[:limit]


def fetch_moe_blog_rss(limit: int = 5):
    raw = fetch_url("https://rss.blog.naver.com/moeblog.xml")
    if not raw:
        return []
    items = []
    try:
        root = ET.fromstring(raw)
        for item in root.findall(".//item")[:limit]:
            title = clean_text(item.findtext("title", ""))
            link = clean_text(item.findtext("link", ""))
            pub_dt = parse_pubdate(item.findtext("pubDate", ""))
            items.append({
                "title": title,
                "title_zh": title,
                "source": "교육부 블로그",
                "link": link,
                "date": pub_dt.strftime("%m.%d") if pub_dt else "",
            })
    except Exception:
        return []
    return items


def tokenize_and_normalize(text: str, stopwords: set, syn_map: dict, specified_terms: list) -> list[str]:
    if not text:
        return []
    found_tokens = []
    work = text

    for term in specified_terms:
        if term in work:
            for _ in range(work.count(term)):
                found_tokens.append(term)
            work = work.replace(term, " ")

    for tok in re.findall(r"[가-힣]{2,15}|[A-Za-z]{2,10}", work):
        w = tok.upper() if tok.isascii() else tok
        if not w.isascii():
            for suf in JOSA_SUFFIXES:
                if len(w) > len(suf) + 1 and w.endswith(suf):
                    w = w[:-len(suf)]
                    break
        found_tokens.append(w)

    cleaned = []
    for raw_w in found_tokens:
        w = raw_w.strip()
        if len(w) < 2 or w in stopwords or OFFICE_PATTERN.search(w):
            continue
        w = syn_map.get(w, w)
        w = syn_map.get(w, w)
        if len(w) < 2 or w in stopwords or OFFICE_PATTERN.search(w):
            continue
        cleaned.append(w)
    return cleaned


def extract_keywords(articles: list, stopwords: set, syn_map: dict, specified_terms: list,
                     top_n: int = 28) -> list[tuple[str, int]]:
    counter = Counter()
    for art in articles:
        toks = tokenize_and_normalize(art.get("title", ""), stopwords, syn_map, specified_terms)
        for w in set(toks):
            counter[w] += 1
    return counter.most_common(top_n)


def render_svg_wordcloud(keywords: list[tuple[str, int]], width: int = 480, height: int = 230,
                         palette: list[str] | None = None) -> str:
    if not keywords:
        return (
            f'<svg viewBox="0 0 {width} {height}" class="wc-svg" xmlns="http://www.w3.org/2000/svg">'
            f'<text x="{width/2}" y="{height/2}" text-anchor="middle" fill="#94a3b8" font-size="14">'
            f'暂无足够关键词数据</text></svg>'
        )

    colors = palette or ["#123456", "#1d4ed8", "#0f766e", "#b45309", "#7c2d12", "#475569", "#4338ca"]
    max_c, min_c = keywords[0][1], keywords[-1][1]
    cx, cy = width / 2.0, height / 2.0
    placed_boxes, svg_elems = [], []

    def estimate_size(word: str, fsize: float) -> tuple[float, float]:
        w_units = sum(0.98 if ord(ch) > 127 else 0.62 for ch in word)
        return (w_units * fsize + 8.0, fsize * 1.18 + 4.0)

    def overlaps(x1, y1, w1, h1) -> bool:
        if x1 < 6 or y1 < 6 or (x1 + w1) > (width - 6) or (y1 + h1) > (height - 6):
            return True
        for bx, by, bw, bh in placed_boxes:
            if not (x1 + w1 <= bx or bx + bw <= x1 or y1 + h1 <= by or by + bh <= y1):
                return True
        return False

    for idx, (word, cnt) in enumerate(keywords):
        ratio = max(0.0, 1.0 - idx / max(len(keywords), 1)) if max_c == min_c else (cnt - min_c) / (max_c - min_c)
        fsize = round(12.5 + (ratio ** 0.85) * 20.5, 1)
        bw, bh = estimate_size(word, fsize)
        found = None
        for step in range(440):
            angle = step * 0.35
            radius = 2.6 * angle
            tx = cx + radius * math.cos(angle) * 1.28 - bw / 2.0
            ty = cy + radius * math.sin(angle) * 0.82 - bh / 2.0
            if not overlaps(tx, ty, bw, bh):
                found = (tx, ty)
                break
        if found is None:
            continue
        tx, ty = found
        placed_boxes.append((tx, ty, bw, bh))
        weight = "900" if idx < 5 else ("700" if idx < 14 else "500")
        esc_word = html.escape(word)
        svg_elems.append(
            f'<text x="{tx + bw / 2.0:.1f}" y="{ty + bh * 0.74:.1f}" text-anchor="middle" '
            f'font-size="{fsize}" font-weight="{weight}" fill="{colors[idx % len(colors)]}">'
            f'{esc_word}<title>{esc_word}: {cnt}篇</title></text>'
        )

    return f'<svg viewBox="0 0 {width} {height}" class="wc-svg" xmlns="http://www.w3.org/2000/svg">{"".join(svg_elems)}</svg>'


def render_top_keyword_pills(keywords: list[tuple[str, int]], limit: int = 6) -> str:
    if not keywords:
        return ""
    pills = [f'<span class="kw-pill">#{html.escape(w)} <b>{c}</b></span>' for w, c in keywords[:limit]]
    return '<div class="kw-bar">' + "".join(pills) + "</div>"


def build_keyword_network_clusters(articles: list, stopwords: set, syn_map: dict, specified_terms: list,
                                   max_nodes: int = 28):
    doc_tokens = []
    doc_freq = Counter()
    seen_titles = set()
    for art in articles:
        t = art.get("title", "")
        if not t or t in seen_titles:
            continue
        seen_titles.add(t)
        toks = sorted(set(tokenize_and_normalize(t, stopwords, syn_map, specified_terms)))
        if len(toks) >= 2:
            doc_tokens.append(toks)
            for w in toks:
                doc_freq[w] += 1

    if not doc_tokens:
        return {"nodes": [], "edges": [], "clusters": [], "modularity": 0.0, "doc_count": 0}

    top_words = [w for w, _ in doc_freq.most_common(max_nodes)]
    top_set = set(top_words)
    edge_weights = Counter()
    for toks in doc_tokens:
        filtered = [w for w in toks if w in top_set]
        for u, v in combinations(filtered, 2):
            if u > v:
                u, v = v, u
            edge_weights[(u, v)] += 1

    edges = sorted([(u, v, w) for (u, v), w in edge_weights.items()], key=lambda x: x[2], reverse=True)[:70]
    adj = defaultdict(dict)
    for u, v, w in edges:
        adj[u][v] = w
        adj[v][u] = w

    active_nodes = [w for w in top_words if w in adj]
    if not active_nodes:
        return {"nodes": [], "edges": [], "clusters": [], "modularity": 0.0, "doc_count": len(doc_tokens)}

    deg = {n: sum(adj[n].values()) for n in active_nodes}
    m2 = sum(deg.values()) or 1.0
    comm = {n: i for i, n in enumerate(active_nodes)}

    for _ in range(25):
        changed = False
        for n in active_nodes:
            cur_c = comm[n]
            neigh_c = defaultdict(float)
            for nb, w in adj[n].items():
                neigh_c[comm[nb]] += w
            comm_tot = defaultdict(float)
            for x, c in comm.items():
                comm_tot[c] += deg[x]

            best_c, best_gain = cur_c, 0.0
            k_i = deg[n]
            k_in_cur = neigh_c.get(cur_c, 0.0)
            tot_cur_wo = comm_tot[cur_c] - k_i
            for cand_c, k_in_cand in neigh_c.items():
                if cand_c == cur_c:
                    continue
                gain = (k_in_cand - k_in_cur) - (k_i * (comm_tot[cand_c] - tot_cur_wo) / m2)
                if gain > best_gain + 1e-9:
                    best_gain, best_c = gain, cand_c
            if best_c != cur_c:
                comm[n] = best_c
                changed = True
        if not changed:
            break

    q_val = sum((adj[u].get(v, 0.0) - (deg[u] * deg[v]) / m2) for u in active_nodes for v in active_nodes if comm[u] == comm[v])
    modularity = round(q_val / m2, 3)

    raw_groups = defaultdict(list)
    for n, c in comm.items():
        raw_groups[c].append(n)
    sorted_groups = sorted(raw_groups.values(), key=lambda g: (len(g), sum(deg[x] for x in g)), reverse=True)

    node_cluster = {}
    cluster_summaries = []
    for c_idx, grp in enumerate(sorted_groups):
        cid = min(c_idx, len(CLUSTER_PALETTE) - 1)
        grp_sorted = sorted(grp, key=lambda x: (deg[x], doc_freq[x]), reverse=True)
        for n in grp_sorted:
            node_cluster[n] = cid
        gset = set(grp_sorted)
        inner = sorted([(u, v, w) for u, v, w in edges if u in gset and v in gset], key=lambda x: x[2], reverse=True)
        if c_idx < len(CLUSTER_PALETTE):
            cluster_summaries.append({
                "id": cid,
                "idx": c_idx + 1,
                "color": CLUSTER_PALETTE[cid][0],
                "bg": CLUSTER_PALETTE[cid][1],
                "keywords": [(w, doc_freq[w], deg[w]) for w in grp_sorted],
                "top_pairs": inner[:3],
            })
        else:
            cluster_summaries[-1]["keywords"].extend([(w, doc_freq[w], deg[w]) for w in grp_sorted])

    nodes_info = [
        {"id": n, "freq": doc_freq[n], "degree": deg[n], "cluster": node_cluster[n],
         "neighbors": sorted(adj[n].items(), key=lambda x: x[1], reverse=True)[:4]}
        for n in active_nodes
    ]
    return {"nodes": nodes_info, "edges": edges, "clusters": cluster_summaries, "modularity": modularity, "doc_count": len(doc_tokens)}


def render_svg_network(net_data: dict, kw_zh_map: dict[str, str], width: int = 980, height: int = 440) -> str:
    nodes, edges = net_data.get("nodes", []), net_data.get("edges", [])
    if not nodes:
        return (
            f'<svg viewBox="0 0 {width} {height}" class="net-svg" xmlns="http://www.w3.org/2000/svg">'
            f'<text x="{width/2}" y="{height/2}" text-anchor="middle" fill="#94a3b8" font-size="14">'
            f'暂无足够共现关键词构成网络</text></svg>'
        )

    rng = random.Random(42)
    num_c = max(1, len({n["cluster"] for n in nodes}))
    centers = {}
    for cid in range(num_c):
        ang = (2.0 * math.pi * cid / num_c) - math.pi / 4.0
        centers[cid] = (width / 2.0 + (width * 0.28 if num_c > 1 else 0) * math.cos(ang),
                        height / 2.0 + (height * 0.24 if num_c > 1 else 0) * math.sin(ang))

    pos = {n["id"]: [centers[n["cluster"]][0] + rng.uniform(-55, 55), centers[n["cluster"]][1] + rng.uniform(-45, 45)] for n in nodes}
    cmap = {n["id"]: n["cluster"] for n in nodes}
    ids = [n["id"] for n in nodes]
    k_opt = math.sqrt((width * height) / max(len(nodes), 1)) * 0.42

    for it in range(110):
        temp = max(1.5, 22.0 * (1.0 - it / 110.0))
        disp = {nid: [0.0, 0.0] for nid in ids}
        for i in range(len(ids)):
            u = ids[i]
            ux, uy = pos[u]
            for j in range(i + 1, len(ids)):
                v = ids[j]
                dx, dy = ux - pos[v][0], uy - pos[v][1]
                dist = math.hypot(dx, dy) + 0.01
                rep = (k_opt * k_opt) / dist * (1.35 if cmap[u] != cmap[v] else 1.0)
                fx, fy = (dx / dist) * rep, (dy / dist) * rep
                disp[u][0] += fx; disp[u][1] += fy
                disp[v][0] -= fx; disp[v][1] -= fy
        for u, v, w in edges:
            if u not in pos or v not in pos:
                continue
            dx, dy = pos[u][0] - pos[v][0], pos[u][1] - pos[v][1]
            dist = math.hypot(dx, dy) + 0.01
            att = (dist * dist) / k_opt * (0.45 + 0.15 * min(w, 6)) * (1.35 if cmap[u] == cmap[v] else 1.0)
            fx, fy = (dx / dist) * att, (dy / dist) * att
            disp[u][0] -= fx; disp[u][1] -= fy
            disp[v][0] += fx; disp[v][1] += fy
        for nid in ids:
            cx, cy = centers[cmap[nid]]
            disp[nid][0] += (cx - pos[nid][0]) * 0.08
            disp[nid][1] += (cy - pos[nid][1]) * 0.08
        for nid in ids:
            dx, dy = disp[nid]
            d = math.hypot(dx, dy) + 0.01
            step = min(d, temp)
            pos[nid][0] = min(width - 75.0, max(75.0, pos[nid][0] + (dx / d) * step))
            pos[nid][1] = min(height - 42.0, max(42.0, pos[nid][1] + (dy / d) * step))

    max_w = max((w for _, _, w in edges), default=1)
    edge_elems = []
    for u, v, w in edges:
        if u not in pos or v not in pos:
            continue
        same = cmap[u] == cmap[v]
        stroke = CLUSTER_PALETTE[cmap[u]][0] if same else "#94a3b8"
        op = round(0.28 + 0.45 * (w / max_w), 2) if same else 0.22
        sw = round(1.0 + 3.2 * (w / max_w), 2)
        dash = "" if same else ' stroke-dasharray="4 3"'
        uz, vz = kw_zh_map.get(u, u), kw_zh_map.get(v, v)
        edge_elems.append(
            f'<line x1="{pos[u][0]:.1f}" y1="{pos[u][1]:.1f}" x2="{pos[v][0]:.1f}" y2="{pos[v][1]:.1f}" '
            f'stroke="{stroke}" stroke-opacity="{op}" stroke-width="{sw}"{dash}>'
            f'<title>{html.escape(uz)} — {html.escape(vz)} (共现 {w}次)</title></line>'
        )

    max_deg = max((n["degree"] for n in nodes), default=1)
    node_elems = []
    for n in nodes:
        nid = n["id"]
        lbl = kw_zh_map.get(nid, nid)
        x, y = pos[nid]
        color, bg = CLUSTER_PALETTE[n["cluster"]]
        r = round(8.0 + 13.0 * (n["degree"] / max_deg), 1)
        fs = round(11.5 + 4.5 * (n["degree"] / max_deg), 1)
        esc = html.escape(lbl)
        tip = f"{lbl} ({nid}) | 聚类 {n['cluster']+1} | 出现 {n['freq']}篇 | 中心度 {n['degree']}"
        node_elems.append(
            f'<g><circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{bg}" stroke="{color}" stroke-width="2.4">'
            f'<title>{html.escape(tip)}</title></circle>'
            f'<text x="{x:.1f}" y="{y + r + 14:.1f}" text-anchor="middle" font-size="{fs}" font-weight="800" '
            f'fill="#0f172a" stroke="#ffffff" stroke-width="3.5" paint-order="stroke">{esc}</text></g>'
        )
    return f'<svg viewBox="0 0 {width} {height}" class="net-svg" xmlns="http://www.w3.org/2000/svg">{"".join(edge_elems)}{"".join(node_elems)}</svg>'


def build_html(today_str: str, weekday_zh: str, moe_news: list, moe_blog: list,
               core_data: dict, sido_data: dict,
               stopwords: set, syn_map: dict, specified_terms: list,
               do_translate: bool = True) -> str:
    def render_rows(articles: list) -> str:
        if not articles:
            return '<tr><td colspan="3" class="empty">暂无最新采集新闻</td></tr>'
        rows = []
        for idx, a in enumerate(articles, 1):
            t_zh = html.escape(a.get("title_zh") or a["title"])
            t_ko = html.escape(a["title"])
            s = html.escape(TERM_KO_TO_ZH.get(a["source"], a["source"]))
            u = html.escape(a["link"])
            d = html.escape(a.get("date", ""))
            sub_ko = f'<div class="orig-ko">{t_ko}</div>' if t_ko != t_zh else ""
            rows.append(
                f'<tr>'
                f'<td class="col-num">{idx:02d}</td>'
                f'<td class="col-src">{s}</td>'
                f'<td class="col-title"><a href="{u}" target="_blank" rel="noopener">{t_zh}</a>'
                f'<span class="col-date">{d}</span>{sub_ko}</td>'
                f'</tr>'
            )
        return "\n".join(rows)

    # 1) 顶部: 4大核心领域 TOP 5 卡片
    top5_cards = []
    for cat_ko, cat_zh, _ in CORE_CATEGORIES:
        arts5 = core_data.get(cat_ko, [])[:5]
        lis = []
        if not arts5:
            lis.append('<li class="empty">暂无采集新闻</li>')
        else:
            for idx, a in enumerate(arts5, 1):
                t_zh = html.escape(a.get("title_zh") or a["title"])
                s = html.escape(TERM_KO_TO_ZH.get(a["source"], a["source"]))
                u = html.escape(a["link"])
                lis.append(
                    f'<li><span class="rank-badge">{idx}</span>'
                    f'<div><a href="{u}" target="_blank" rel="noopener">{t_zh}</a> '
                    f'<span class="mini-src">[{s}]</span></div></li>'
                )
        top5_cards.append(
            f'<div class="top5-card">\n'
            f'  <div class="top5-head"><h3>{cat_zh}</h3><a class="more-link" href="#cat-{cat_ko}">查看全部 TOP 10 →</a></div>\n'
            f'  <ol>{"".join(lis)}</ol>\n'
            f'</div>'
        )

    # 2) 提取韩语关键词与网络聚类（基于精确韩语停用词/同义词）
    all_sido_articles = [a for ko_name, _ in SIDO_OFFICES for a in sido_data.get(ko_name, [])]
    all_edu_articles = (
        moe_news + moe_blog
        + [a for cat_ko, _, _ in CORE_CATEGORIES for a in core_data.get(cat_ko, [])]
        + all_sido_articles
    )
    local_edu_articles = core_data.get("교육행정일반", []) + all_sido_articles

    kw_all_ko = extract_keywords(all_edu_articles, stopwords, syn_map, specified_terms, top_n=36)
    kw_law_ko = extract_keywords(core_data.get("교육법", []), stopwords, syn_map, specified_terms, top_n=24)
    kw_fin_ko = extract_keywords(core_data.get("교육재정", []), stopwords, syn_map, specified_terms, top_n=24)
    kw_local_ko = extract_keywords(local_edu_articles, stopwords, syn_map, specified_terms, top_n=24)
    kw_sido_ko = extract_keywords(all_sido_articles, stopwords, syn_map, specified_terms, top_n=24)

    net_data = build_keyword_network_clusters(all_edu_articles, stopwords, syn_map, specified_terms, max_nodes=28)

    # 将所有关键词统一翻译为简体中文
    all_kw_strings = (
        [w for w, _ in kw_all_ko + kw_law_ko + kw_fin_ko + kw_local_ko + kw_sido_ko]
        + [n["id"] for n in net_data["nodes"]]
    )
    if do_translate:
        kw_zh_map = batch_translate_texts(all_kw_strings, max_workers=8)
    else:
        kw_zh_map = {w: TERM_KO_TO_ZH.get(w, w) for w in all_kw_strings}

    def map_kws_to_zh(kws_ko: list[tuple[str, int]]) -> list[tuple[str, int]]:
        merged = Counter()
        for w, c in kws_ko:
            merged[kw_zh_map.get(w, w)] += c
        return merged.most_common(len(kws_ko))

    kw_all = map_kws_to_zh(kw_all_ko)
    kw_law = map_kws_to_zh(kw_law_ko)
    kw_fin = map_kws_to_zh(kw_fin_ko)
    kw_local = map_kws_to_zh(kw_local_ko)
    kw_sido = map_kws_to_zh(kw_sido_ko)

    wc_all_svg = render_svg_wordcloud(kw_all, width=960, height=220,
                                      palette=["#0f2942", "#1d4ed8", "#0f766e", "#b45309", "#9f1239", "#334155"])
    wc_sub_configs = [
        ("教育法规", kw_law, ["#1e3a8a", "#1d4ed8", "#3b82f6", "#4338ca", "#334155"]),
        ("教育财政", kw_fin, ["#065f46", "#0f766e", "#047857", "#0d9488", "#1e293b"]),
        ("地方教育", kw_local, ["#92400e", "#b45309", "#d97706", "#7c2d12", "#475569"]),
        ("各地教育厅", kw_sido, ["#6b21a8", "#7e22ce", "#9333ea", "#4338ca", "#334155"]),
    ]
    wc_sub_cards = []
    for title_wc, kws, pal in wc_sub_configs:
        svg_html = render_svg_wordcloud(kws, width=460, height=210, palette=pal)
        wc_sub_cards.append(
            f'<div class="wc-card">\n'
            f'  <div class="wc-card-head"><h3>{title_wc} 核心关键词</h3></div>\n'
            f'  {svg_html}\n'
            f'  {render_top_keyword_pills(kws, 5)}\n'
            f'</div>'
        )

    # 3) 关键词共现网络聚类分析
    net_svg = render_svg_network(net_data, kw_zh_map, width=980, height=440)
    cluster_cards_html = []
    for cl in net_data["clusters"]:
        top2 = " · ".join(kw_zh_map.get(w, w) for w, _, _ in cl["keywords"][:2])
        lbl = f"聚类 {cl['idx']}: {top2}"
        kw_tags = "".join(
            f'<span class="cl-kw" style="border-color:{cl["color"]}; background:{cl["bg"]}; color:{cl["color"]}">'
            f'{html.escape(kw_zh_map.get(w, w))} <small>({f}篇·中心度{d})</small></span>'
            for w, f, d in cl["keywords"][:8]
        )
        pair_str = " / ".join(
            f'{html.escape(kw_zh_map.get(u, u))}↔{html.escape(kw_zh_map.get(v, v))}({w})'
            for u, v, w in cl["top_pairs"]
        ) or "单独关联"
        cluster_cards_html.append(
            f'<div class="cl-card" style="border-top: 4px solid {cl["color"]}">\n'
            f'  <div class="cl-title" style="color:{cl["color"]}">{html.escape(lbl)}</div>\n'
            f'  <div class="cl-kws">{kw_tags}</div>\n'
            f'  <div class="cl-pairs"><b>主要共现词对:</b> {pair_str}</div>\n'
            f'</div>'
        )

    # 4) 4大领域 TOP 10 详细列表
    core_blocks = []
    for cat_ko, cat_zh, _ in CORE_CATEGORIES:
        arts = core_data.get(cat_ko, [])[:10]
        core_blocks.append(
            f'<section class="clip-section" id="cat-{cat_ko}">\n'
            f'  <div class="sec-head"><h2>{cat_zh} <span class="badge">TOP {len(arts)}</span></h2></div>\n'
            f'  <table class="clip-table"><tbody>{render_rows(arts)}</tbody></table>\n'
            f'</section>'
        )

    # 5) 17个市·道教育厅新闻（各5篇）
    sido_cards = []
    for ko_name, zh_name in SIDO_OFFICES:
        arts = sido_data.get(ko_name, [])[:5]
        lis = []
        if not arts:
            lis.append('<li class="empty">暂无最新新闻</li>')
        else:
            for a in arts:
                t_zh = html.escape(a.get("title_zh") or a["title"])
                s = html.escape(a["source"])
                u = html.escape(a["link"])
                lis.append(
                    f'<li><a href="{u}" target="_blank" rel="noopener">{t_zh}</a> '
                    f'<span class="mini-src">[{s}]</span></li>'
                )
        sido_cards.append(
            f'<div class="sido-card">\n'
            f'  <h3>{zh_name}</h3>\n'
            f'  <ul>{"".join(lis)}</ul>\n'
            f'</div>'
        )

    moe_all = moe_news + moe_blog
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>韩国教育新闻每日简报 ({today_str})</title>
<style>
  :root {{ --navy: #123456; --border: #d8e1e8; --text: #1f2937; --muted: #64748b; }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: 'Microsoft YaHei', 'PingFang SC', 'Noto Sans SC', sans-serif;
    background: #eef2f6; color: var(--text); line-height: 1.55; padding: 20px 12px 48px;
  }}
  a {{ color: #111827; text-decoration: none; }}
  a:hover {{ color: #0b57d0; text-decoration: underline; }}

  .container {{
    max-width: 1120px; margin: 0 auto; background: #fff;
    box-shadow: 0 6px 24px rgba(0,0,0,0.08); border-radius: 10px; overflow: hidden;
  }}
  .masthead {{
    background: linear-gradient(120deg, #dff0fb 0%, #f4f9fd 55%, #ffffff 100%);
    border-bottom: 3px solid var(--navy); padding: 26px 34px 20px;
    display: flex; justify-content: space-between; align-items: flex-end; flex-wrap: wrap; gap: 12px;
  }}
  .masthead h1 {{ font-size: 28px; color: var(--navy); letter-spacing: -0.3px; }}
  .masthead .sub {{ font-size: 14px; color: #334155; margin-top: 4px; font-weight: 700; }}

  .nav-pills {{
    display: flex; flex-wrap: wrap; gap: 7px; padding: 11px 34px;
    background: #f8fafc; border-bottom: 1px solid var(--border); position: sticky; top: 0; z-index: 10;
  }}
  .nav-pills a {{
    font-size: 12.5px; font-weight: 700; color: var(--navy); background: #fff;
    border: 1px solid #cbd5e1; border-radius: 999px; padding: 5px 12px;
  }}
  .nav-pills a:hover {{ background: var(--navy); color: #fff; text-decoration: none; }}

  .content {{ padding: 24px 34px 36px; }}
  .clip-section {{ margin-bottom: 34px; }}
  .sec-head {{
    border-bottom: 2px solid var(--navy); padding-bottom: 6px; margin-bottom: 12px;
    display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 8px;
  }}
  .sec-head h2 {{ font-size: 18px; color: var(--navy); }}
  .sec-note {{ font-size: 12px; color: var(--muted); }}
  .badge {{
    display: inline-block; font-size: 11px; background: var(--navy); color: #fff;
    padding: 2px 8px; border-radius: 999px; vertical-align: middle; margin-left: 6px;
  }}

  .top5-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 16px; }}
  .top5-card {{ border: 1.5px solid #cbd5e1; border-radius: 10px; padding: 14px 16px; background: #fbfdff; }}
  .top5-head {{
    display: flex; justify-content: space-between; align-items: center;
    border-bottom: 1.5px solid #dbeafe; padding-bottom: 7px; margin-bottom: 9px;
  }}
  .top5-head h3 {{ font-size: 15.5px; color: var(--navy); }}
  .more-link {{ font-size: 11.5px; font-weight: 700; color: #2563eb; }}
  .top5-card ol {{ list-style: none; }}
  .top5-card li {{
    font-size: 13.5px; padding: 5px 0; border-bottom: 1px dotted #e2e8f0;
    display: flex; align-items: flex-start; gap: 7px;
  }}
  .top5-card li:last-child {{ border-bottom: none; }}
  .rank-badge {{
    display: inline-flex; align-items: center; justify-content: center; width: 19px; height: 19px;
    border-radius: 4px; background: var(--navy); color: #fff; font-size: 11px; font-weight: 800;
    flex-shrink: 0; margin-top: 2px;
  }}

  .wc-main-box, .net-box {{
    border: 1.5px solid #cbd5e1; border-radius: 10px; padding: 14px 16px; background: #fff; margin-bottom: 16px;
  }}
  .wc-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 16px; }}
  .wc-card {{ border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; background: #fcfdff; }}
  .wc-card-head {{ border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; margin-bottom: 6px; }}
  .wc-card-head h3 {{ font-size: 14.5px; color: var(--navy); }}
  .wc-svg {{ width: 100%; height: auto; display: block; background: #fff; border-radius: 6px; }}
  .kw-bar {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; padding-top: 8px; border-top: 1px dashed #e2e8f0; }}
  .kw-pill {{ font-size: 11.5px; background: #eff6ff; color: #1e3a8a; border: 1px solid #bfdbfe; border-radius: 999px; padding: 2px 9px; }}
  .kw-pill b {{ margin-left: 2px; color: #0f766e; }}

  .net-svg {{ width: 100%; height: auto; display: block; background: #fafcff; border: 1px solid #e2e8f0; border-radius: 8px; }}
  .net-meta {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: #475569; margin-bottom: 10px; }}
  .cl-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px; }}
  .cl-card {{ border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; background: #fcfdff; }}
  .cl-title {{ font-size: 14px; font-weight: 800; margin-bottom: 8px; }}
  .cl-kws {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }}
  .cl-kw {{ font-size: 11.5px; font-weight: 700; border: 1px solid; border-radius: 999px; padding: 2px 9px; }}
  .cl-kw small {{ font-weight: 500; opacity: 0.85; }}
  .cl-pairs {{ font-size: 12px; color: #475569; }}

  .clip-table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
  .clip-table tr {{ border-bottom: 1px solid #edf2f7; }}
  .clip-table tr:hover {{ background: #f8fafc; }}
  .clip-table td {{ padding: 8px 6px; vertical-align: top; }}
  .col-num {{ width: 34px; color: #94a3b8; font-weight: 700; font-size: 12px; }}
  .col-src {{ width: 115px; font-weight: 700; color: #1e3a5f; white-space: nowrap; }}
  .col-title {{ font-weight: 600; }}
  .col-date {{ margin-left: 8px; font-size: 11.5px; color: var(--muted); white-space: nowrap; font-weight: 400; }}
  .orig-ko {{ font-size: 11.5px; color: #64748b; font-weight: 400; margin-top: 2px; }}
  .empty {{ color: #94a3b8; font-size: 13px; padding: 10px 4px; }}

  .sido-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 16px; margin-top: 12px; }}
  .sido-card {{ border: 1px solid var(--border); border-radius: 8px; padding: 14px 16px; background: #fcfdff; }}
  .sido-card h3 {{ font-size: 15px; color: var(--navy); border-bottom: 1.5px solid #dbeafe; padding-bottom: 6px; margin-bottom: 8px; }}
  .sido-card ul {{ list-style: none; }}
  .sido-card li {{ font-size: 13px; padding: 4px 0; border-bottom: 1px dotted #e2e8f0; }}
  .sido-card li:last-child {{ border-bottom: none; }}
  .mini-src {{ font-size: 11.5px; color: var(--muted); }}

  .footer {{ text-align: center; font-size: 12px; color: var(--muted); padding: 18px; border-top: 1px solid var(--border); background: #f8fafc; }}

  @media (max-width: 760px) {{
    .top5-grid, .wc-grid, .cl-grid, .sido-grid {{ grid-template-columns: 1fr; }}
    .nav-pills {{ flex-wrap: nowrap; overflow-x: auto; -webkit-overflow-scrolling: touch; white-space: nowrap; padding: 10px 14px; }}
    body {{ padding: 0 0 36px; }}
    .container {{ border-radius: 0; box-shadow: none; }}
    .masthead, .content {{ padding-left: 16px; padding-right: 16px; }}
    .col-src {{ width: 80px; font-size: 12px; }}
  }}
</style>
</head>
<body>
<div class="container">
  <header class="masthead">
    <div>
      <h1>韩国教育新闻每日简报</h1>
      <div class="sub">{today_str} ({weekday_zh}) · 教育行政 · 高等教育 · 17个市·道教育厅动态</div>
    </div>
    <div style="font-size:12px; color:#475569;">共分析 {len(all_edu_articles)} 篇新闻 · 点击标题直达韩语原文</div>
  </header>

  <nav class="nav-pills">
    <a href="#top5-summary">领域热点 TOP 5</a>
    <a href="#wordclouds">核心词云</a>
    <a href="#network-cluster">网络聚类分析</a>
    <a href="#moe">韩国教育部动态</a>
    <a href="#cat-교육재정">教育财政</a>
    <a href="#cat-교육법">教育法规</a>
    <a href="#cat-교육행정일반">教育行政综合</a>
    <a href="#cat-고등교육">高等教育</a>
    <a href="#sido">17个市·道教育厅</a>
  </nav>

  <main class="content">
    <section class="clip-section" id="top5-summary">
      <div class="sec-head">
        <h2>各领域热点新闻 TOP 5 <span class="badge">速览</span></h2>
        <span class="sec-note">按热度排名与主流媒体权重精选前5篇</span>
      </div>
      <div class="top5-grid">{"".join(top5_cards)}</div>
    </section>

    <section class="clip-section" id="wordclouds">
      <div class="sec-head">
        <h2>今日韩国教育核心关键词词云 <span class="badge">停用词过滤·同义词归并</span></h2>
        <span class="sec-note">悬停词语可查看出现篇数</span>
      </div>
      <div class="wc-main-box">
        <div class="wc-card-head"><h3>今日韩国教育新闻综合关键词 ({len(all_edu_articles)}篇)</h3></div>
        {wc_all_svg}
        {render_top_keyword_pills(kw_all, 8)}
      </div>
      <div class="wc-grid">{"".join(wc_sub_cards)}</div>
    </section>

    <section class="clip-section" id="network-cluster">
      <div class="sec-head">
        <h2>关键词共现网络聚类分析 <span class="badge">{len(net_data["clusters"])}个主题聚类 · 模块度 Q={net_data["modularity"]}</span></h2>
        <span class="sec-note">节点大小=连接中心度 · 实线=聚类内共现 · 虚线=跨聚类共现</span>
      </div>
      <div class="net-box">
        <div class="net-meta">
          <span><b>分析文档数:</b> {net_data.get("doc_count", 0)}篇（去重）</span>
          <span><b>核心节点:</b> {len(net_data["nodes"])}个</span>
          <span><b>共现连线:</b> {len(net_data["edges"])}条</span>
          <span><b>模块度 (Q):</b> {net_data["modularity"]}</span>
        </div>
        {net_svg}
      </div>
      <div class="cl-grid">{"".join(cluster_cards_html)}</div>
    </section>

    <section class="clip-section" id="moe">
      <div class="sec-head">
        <h2>韩国教育部重要新闻与官方博客 <span class="badge">TOP {len(moe_all)}</span></h2>
      </div>
      <table class="clip-table"><tbody>{render_rows(moe_all)}</tbody></table>
    </section>

    {"".join(core_blocks)}

    <section class="clip-section" id="sido">
      <div class="sec-head">
        <h2>韩国17个市·道教育厅主要新闻 <span class="badge">各厅5篇</span></h2>
      </div>
      <div class="sido-grid">{"".join(sido_cards)}</div>
    </section>
  </main>

  <footer class="footer">
    每日自动采集并翻译生成的韩国教育政策与行政研究简报（简体中文版）。
  </footer>
</div>
</body>
</html>
"""


def load_config(base_dir: str) -> dict:
    cfg_path = os.path.join(base_dir, "config.json")
    default_cfg = {"sync_folder": "%USERPROFILE%\\OneDrive\\韩国教育简报"}
    if not os.path.exists(cfg_path):
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(default_cfg, f, ensure_ascii=False, indent=2)
        return default_cfg
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            default_cfg.update(json.load(f))
    except Exception:
        pass
    return default_cfg


def main():
    parser = argparse.ArgumentParser(description="韩国教育新闻每日简报（简体中文自动翻译版）")
    parser.add_argument("--days", type=int, default=2, help="采集最近几天的新闻（默认2天）")
    parser.add_argument("--out-dir", default="briefings", help="HTML输出目录")
    parser.add_argument("--no-open", action="store_true", help="生成后不自动打开浏览器")
    args = parser.parse_args()

    base_dir = os.path.dirname(os.path.abspath(__file__))
    stopwords, syn_map, specified_terms = load_dictionaries(base_dir)
    cfg = load_config(base_dir)

    now = dt.datetime.now()
    weekdays_zh = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
    today_str = now.strftime("%Y年%m月%d日")
    weekday_zh = weekdays_zh[now.weekday()]
    file_date = now.strftime("%Y-%m-%d")

    print(f"[{today_str} ({weekday_zh})] 开始采集韩国教育新闻并自动翻译为简体中文...")

    core_data = {}
    sido_data = {}
    moe_news = []
    moe_blog = []

    with ThreadPoolExecutor(max_workers=8) as ex:
        futures = {}
        futures[ex.submit(fetch_google_news_rss, "교육부", args.days, 10)] = ("moe_news", None)
        futures[ex.submit(fetch_moe_blog_rss, 5)] = ("moe_blog", None)
        for cat_ko, _, query in CORE_CATEGORIES:
            futures[ex.submit(fetch_google_news_rss, query, args.days, 15)] = ("core", cat_ko)
        for office_ko, _ in SIDO_OFFICES:
            futures[ex.submit(fetch_google_news_rss, f'"{office_ko}"', args.days, 5)] = ("sido", office_ko)

        for fut in as_completed(futures):
            kind, key = futures[fut]
            res = fut.result()
            if kind == "moe_news":
                moe_news = res
            elif kind == "moe_blog":
                moe_blog = res
            elif kind == "core":
                core_data[key] = res
            elif kind == "sido":
                sido_data[key] = res

    # 并发翻译所有新闻标题（去重，避免重复请求）
    all_articles = (
        moe_news + moe_blog
        + [a for c_ko, _, _ in CORE_CATEGORIES for a in core_data.get(c_ko, [])]
        + [a for o_ko, _ in SIDO_OFFICES for a in sido_data.get(o_ko, [])]
    )
    print(f"  -> 共采集 {len(all_articles)} 篇新闻，正在并发翻译标题为简体中文...")
    title_map = batch_translate_texts([a["title"] for a in all_articles], max_workers=8)
    for a in all_articles:
        a["title_zh"] = title_map.get(a["title"], a["title"])

    os.makedirs(args.out_dir, exist_ok=True)
    out_path = os.path.abspath(os.path.join(args.out_dir, f"daily_clipping_zh_{file_date}.html"))
    index_path = os.path.abspath(os.path.join(base_dir, "index.html"))
    html_text = build_html(
        today_str, weekday_zh, moe_news, moe_blog, core_data, sido_data,
        stopwords, syn_map, specified_terms, do_translate=True
    )
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_text)
    with open(index_path, "w", encoding="utf-8") as f:
        f.write(html_text)

    sync_folder = cfg.get("sync_folder", "")
    if sync_folder:
        try:
            dest_dir = os.path.expandvars(os.path.expanduser(sync_folder))
            os.makedirs(dest_dir, exist_ok=True)
            shutil.copy2(index_path, os.path.join(dest_dir, "韩国教育新闻每日简报.html"))
            print(f"[云同步完成] {os.path.join(dest_dir, '韩国教育新闻每日简报.html')}")
        except Exception:
            pass

    print(f"[完成] 简体中文版简报已生成: {out_path}")
    if not args.no_open:
        webbrowser.open(f"file:///{index_path}")


if __name__ == "__main__":
    main()
