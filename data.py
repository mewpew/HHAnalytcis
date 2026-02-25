import csv
import time
import re
import requests
from bs4 import BeautifulSoup

API_BASE_URL = "https://api.hh.ru"
VACANCIES_SEARCH_URL = f"{API_BASE_URL}/vacancies"
VACANCY_DETAIL_URL = f"{API_BASE_URL}/vacancies/{{id}}"

USER_AGENT = "hh-business-analyst-parser/1.1"

AREA_RUSSIA = 113
PER_PAGE = 100
REQUEST_DELAY_SECONDS = 0.3
DETAIL_REQUEST_DELAY_SECONDS = 0.2
RATE_LIMIT_SLEEP_SECONDS = 2

MAX_RETRIES = 5
RETRY_DELAY_SECONDS = 2

OUTPUT_FILE = "hh_business_analyst_vacancies.csv"

RUSSIAN_QUERIES = [
    # Прямые названия
    "бизнес-аналитик",
    "бизнес аналитик",
    "системный аналитик",
    "аналитик бизнес-процессов",
    "бизнес анализ",
    "бизнес-анализ",
    "системный анализ",
    
    # С вариациями
    "бизнес аналитик it",
    "бизнес-аналитик it",
    "системный аналитик it",
    "аналитик it",
    
    # Специализации
    "аналитик требований",
    "бизнес-аналитик 1с",
    "бизнес аналитик 1с",
    "аналитик би",
    "аналитик bi",
    "аналитик BI",
    "data analyst бизнес",
]

ENGLISH_QUERIES = [
    # Основные
    "business analyst",
    "business analyst it",
    "business systems analyst",
    "system analyst",
    "business analysis",
    "systems analyst",
    
    # Специализированные
    "ba analyst",
    "business analyst ba",
    "business analyst it",
    "it business analyst",
    "business intelligence analyst",
    "bi analyst",
    
    # Process-oriented
    "process analyst",
    "business process analyst",
    "requirements analyst",
    "business requirements analyst",
    
    # Project-oriented
    "project analyst",
    "project business analyst",
    "agile business analyst",
    "scrum business analyst",
]

SEARCH_QUERIES = RUSSIAN_QUERIES + ENGLISH_QUERIES


SKILLS_BLOCK_REGEX = re.compile(
    r"(?:Требования|Навыки|Requirements|Skills)\s*[:\-]?\s*(.+?)(?:\n\n|\Z)",
    re.IGNORECASE | re.DOTALL,
)

SKILL_SPLIT_REGEX = re.compile(r"[•\-–—\n]")


def get_json_with_retry(url, params=None, headers=None):
    for attempt in range(MAX_RETRIES):
        try:
            response = requests.get(url, params=params, headers=headers, timeout=30)
            if response.status_code == 429:  # Too many requests
                time.sleep(RETRY_DELAY_SECONDS)
                continue
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(e)
            time.sleep(RETRY_DELAY_SECONDS)
    print("Не удалось получить данные после нескольких попыток")
    return None


def extract_skills_from_html(description_html):
    if not description_html:
        return ""

    # 1. Парсим HTML
    soup = BeautifulSoup(description_html, "html.parser")

    # 2. Извлекаем текст из <li>, <p> и <br>
    texts = []
    for li in soup.find_all("li"):
        t = li.get_text(separator=" ", strip=True)
        if t:
            texts.append(t)
    if not texts:
        # fallback: весь текст
        texts = [soup.get_text(separator=" ", strip=True)]

    # 3. Соединяем в одну строку
    text_block = " | ".join(texts)

    # 4. Разбиваем по маркерам
    skills = []
    for part in re.split(r"[•\-\—\|]", text_block):
        skill = part.strip()
        if 2 < len(skill) < 50:
            skills.append(skill)

    # 5. Убираем дубли
    return ", ".join(dict.fromkeys(skills))


def get_vacancy_details(vacancy_id):
    data = get_json_with_retry(VACANCY_DETAIL_URL.format(id=vacancy_id))
    if not data:
        return None

    time.sleep(DETAIL_REQUEST_DELAY_SECONDS)
    return data


def write_vacancies_for_query(query, writer, seen_ids):
    page = 0

    while True:
        params = {
            "text": query,
            "search_field": "name",
            "area": AREA_RUSSIA,
            "page": page,
            "per_page": PER_PAGE,
            "order_by": "publication_time",
        }

        data = get_json(VACANCIES_SEARCH_URL, params=params)
        if not data:
            continue

        items = data.get("items", [])
        if not items:
            break

        for vacancy in items:
            vacancy_id = vacancy.get("id")
            if vacancy_id in seen_ids:
                continue

            seen_ids.add(vacancy_id)

            details = get_vacancy_details(vacancy_id) or {}
            description = details.get("description", "")

            salary = vacancy.get("salary") or {}

            writer.writerow({
                "id": vacancy_id,
                "name": vacancy.get("name"),
                "query": query,
                "company": vacancy.get("employer", {}).get("name"),
                "city": vacancy.get("area", {}).get("name"),
                "experience": vacancy.get("experience", {}).get("name"),
                "salary_from": salary.get("from"),
                "salary_to": salary.get("to"),
                "currency": salary.get("currency"),
                "skills": extract_skills_from_html(description),
                "published_at": vacancy.get("published_at"),
                "url": vacancy.get("alternate_url"),
            })

        page += 1
        if page >= data.get("pages", 0):
            break

        time.sleep(REQUEST_DELAY_SECONDS)


def main():
    seen_ids = set()

    fieldnames = [
        "id",
        "name",
        "query",
        "company",
        "city",
        "experience",
        "salary_from",
        "salary_to",
        "currency",
        "skills",
        "published_at",
        "url",
    ]

    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";")
        writer.writeheader()

        for query in SEARCH_QUERIES:
            print(f'Ищем "{query}"')
            write_vacancies_for_query(query, writer, seen_ids)


if __name__ == "__main__":
    main()