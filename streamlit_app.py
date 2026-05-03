import os
import re
import requests
import streamlit as st

NOTION_TOKEN = st.secrets["NOTION_TOKEN"]
DB_1_ID = st.secrets["DB_1_ID"]
DB_2_ID = st.secrets["DB_2_ID"]

HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Content-Type": "application/json",
    "Notion-Version": "2022-06-28",
}


def parse_names(raw):
    names = re.split(r"[,\s]+", raw.strip())
    return [n.strip() for n in names if n.strip()]


def parse_attendance(text):
    date_match = re.search(r"(\d+)월\s*(\d+)일", text)
    if not date_match:
        raise ValueError("날짜를 찾을 수 없어요. 'N월 N일' 형식인지 확인해주세요.")
    month, day = date_match.group(1), date_match.group(2)
    date_str = f"{month}/{day}"

    part1_names, part2_names = [], []
    current_part = None

    for line in text.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        if "1부" in line:
            current_part = 1
            after_sep = re.split(r"1부\s*[:–-]\s*", line, maxsplit=1)
            if len(after_sep) > 1 and after_sep[1].strip():
                part1_names.extend(parse_names(after_sep[1]))
        elif "2부" in line:
            current_part = 2
            after_sep = re.split(r"2부\s*[:–-]\s*", line, maxsplit=1)
            if len(after_sep) > 1 and after_sep[1].strip():
                part2_names.extend(parse_names(after_sep[1]))
        elif current_part == 1:
            part1_names.extend(parse_names(line))
        elif current_part == 2:
            part2_names.extend(parse_names(line))

    return date_str, part1_names, part2_names


def get_all_pages(db_id):
    pages = {}
    payload = {}
    while True:
        res = requests.post(
            f"https://api.notion.com/v1/databases/{db_id}/query",
            headers=HEADERS, json=payload,
        )
        res.raise_for_status()
        data = res.json()
        for page in data["results"]:
            title_prop = page["properties"].get("이름") or page["properties"].get("Name")
            if title_prop and title_prop["title"]:
                name = title_prop["title"][0]["plain_text"]
                pages[name] = page["id"]
        if not data["has_more"]:
            break
        payload["start_cursor"] = data["next_cursor"]
    return pages


def ensure_date_property(db_id, date_str):
    res = requests.get(f"https://api.notion.com/v1/databases/{db_id}", headers=HEADERS)
    res.raise_for_status()
    if date_str not in res.json().get("properties", {}):
        res2 = requests.patch(
            f"https://api.notion.com/v1/databases/{db_id}",
            headers=HEADERS,
            json={"properties": {date_str: {"rich_text": {}}}},
        )
        res2.raise_for_status()


def mark_attendance(page_id, date_str):
    res = requests.patch(
        f"https://api.notion.com/v1/pages/{page_id}",
        headers=HEADERS,
        json={"properties": {date_str: {"rich_text": [{"text": {"content": "O"}}]}}},
    )
    res.raise_for_status()


def update_total(pages, date_str, count):
    if "합계" in pages:
        requests.patch(
            f"https://api.notion.com/v1/pages/{pages['합계']}",
            headers=HEADERS,
            json={"properties": {date_str: {"rich_text": [{"text": {"content": str(count)}}]}}},
        ).raise_for_status()


# ── UI ──────────────────────────────────────────────
st.set_page_config(page_title="디모데 출석 체크", page_icon="✅")
st.title("✅ 디모데 출석 체크")

text = st.text_area(
    "카톡 출석 텍스트 붙여넣기",
    height=180,
    placeholder="5월 3일 디모데부 참석자\n\n1부 : 김시온, 김다영\n2부 : 권선미, 김예빈",
)

if st.button("출석 체크 실행", type="primary", use_container_width=True):
    if not text.strip():
        st.warning("텍스트를 먼저 붙여넣어 주세요.")
    else:
        try:
            date_str, part1, part2 = parse_attendance(text)
            st.info(f"날짜: **{date_str}** | 1부 {len(part1)}명 / 2부 {len(part2)}명")

            with st.spinner("노션에 업데이트 중..."):
                ensure_date_property(DB_1_ID, date_str)
                db1 = get_all_pages(DB_1_ID)
                ensure_date_property(DB_2_ID, date_str)
                db2 = get_all_pages(DB_2_ID)

            col1, col2 = st.columns(2)
            count1, count2 = 0, 0

            with col1:
                st.subheader("1부")
                for name in part1:
                    if name in db1 and name != "합계":
                        mark_attendance(db1[name], date_str)
                        st.success(f"✓ {name}")
                        count1 += 1
                    elif name != "합계":
                        st.error(f"✗ {name} — DB에 없음")

            with col2:
                st.subheader("2부")
                for name in part2:
                    if name in db2 and name != "합계":
                        mark_attendance(db2[name], date_str)
                        st.success(f"✓ {name}")
                        count2 += 1
                    elif name != "합계":
                        st.error(f"✗ {name} — DB에 없음")

            update_total(db1, date_str, count1)
            update_total(db2, date_str, count2)
            st.success(f"합계 — 1부 **{count1}명** / 2부 **{count2}명**")
            st.balloons()

        except Exception as e:
            st.error(f"오류: {e}")
