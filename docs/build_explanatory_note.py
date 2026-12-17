"""Build the explanatory note (пояснительная записка) for Orbita Trends.

Run from the project root:
    ../orbita_course_work/backend/.venv/Scripts/python.exe docs/build_explanatory_note.py

The document follows the formatting requirements of the TR: Times New Roman 12 pt,
1.5 line spacing, margins 3/2/2/2 cm, page numbers in the footer.
It is written to the repository docs/ and copied to KPOcw next to the other reports.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
KPOcw = ROOT.parent
DOCS = ROOT / "docs"
FILENAME = "Пояснительная_записка_Орбита_Тренды_Пруидзе_И.К.docx"


def set_font(run, size=12, bold=False, italic=False, name="Times New Roman", color=None):
    run.font.name = name
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), name)


def add_page_number_footer(doc: Document) -> None:
    for section in doc.sections:
        footer = section.footer
        para = footer.paragraphs[0]
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = para.add_run()
        fld1 = OxmlElement("w:fldChar")
        fld1.set(qn("w:fldCharType"), "begin")
        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = " PAGE "
        fld2 = OxmlElement("w:fldChar")
        fld2.set(qn("w:fldCharType"), "end")
        run._r.append(fld1)
        run._r.append(instr)
        run._r.append(fld2)
        set_font(run, size=12)


def shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


class Note:
    def __init__(self):
        self.doc = Document()
        section = self.doc.sections[0]
        section.page_width = Cm(21)
        section.page_height = Cm(29.7)
        section.left_margin = Cm(3)
        section.right_margin = Cm(2)
        section.top_margin = Cm(2)
        section.bottom_margin = Cm(2)
        normal = self.doc.styles["Normal"]
        normal.font.name = "Times New Roman"
        normal.font.size = Pt(12)
        normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        normal.paragraph_format.line_spacing = 1.5
        normal.paragraph_format.space_after = Pt(0)
        add_page_number_footer(self.doc)
        self.fig_no = 0
        self.tab_no = 0
        self._title_page()

    def _title_page(self) -> None:
        doc = self.doc
        for line in (
            "МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ РОССИЙСКОЙ ФЕДЕРАЦИИ",
            "федеральное государственное бюджетное образовательное учреждение",
            "высшего образования",
            "«УЛЬЯНОВСКИЙ ГОСУДАРСТВЕННЫЙ ТЕХНИЧЕСКИЙ УНИВЕРСИТЕТ»",
        ):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.line_spacing = 1.15
            set_font(p.add_run(line), size=12)
        for _ in range(7):
            doc.add_paragraph()
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_font(p.add_run("КУРСОВАЯ РАБОТА"), size=16, bold=True)
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_font(p.add_run("по дисциплине «Системы искусственного интеллекта»"), size=12)
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(10)
        set_font(
            p.add_run(
                "«Разработка системы прогнозирования тематических трендов на основе "
                "факторного анализа и аппарата нечёткой логики»"
            ),
            size=13,
            bold=True,
        )
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_font(p.add_run("Пояснительная записка"), size=12, italic=True)
        for _ in range(5):
            doc.add_paragraph()
        for text, bold in (
            ("Выполнил студент", False),
            ("группы ПИбд-33", False),
            ("Пруидзе И.К.", True),
            ("", False),
            ("Проверил:", False),
            ("______________", False),
        ):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p.paragraph_format.right_indent = Cm(1.5)
            p.paragraph_format.line_spacing = 1.15
            set_font(p.add_run(text), size=12, bold=bold)
        for _ in range(4):
            doc.add_paragraph()
        for text in ("Ульяновск", "2026"):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.line_spacing = 1.15
            set_font(p.add_run(text), size=12)
        doc.add_page_break()

    def h1(self, text: str) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.keep_with_next = True
        set_font(p.add_run(text), size=13, bold=True)

    def h2(self, text: str) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.keep_with_next = True
        set_font(p.add_run(text), size=12, bold=True)

    def p(self, text: str, *, indent: bool = True, size: int = 12, align=WD_ALIGN_PARAGRAPH.JUSTIFY) -> None:
        p = self.doc.add_paragraph()
        p.alignment = align
        if indent:
            p.paragraph_format.first_line_indent = Cm(1.25)
        p.paragraph_format.space_after = Pt(0)
        parts = text.split("**")
        for i, part in enumerate(parts):
            if part:
                set_font(p.add_run(part), size=size, bold=(i % 2 == 1))

    def bullets(self, items: list[str]) -> None:
        for item in items:
            p = self.doc.add_paragraph(style="List Bullet")
            p.paragraph_format.line_spacing = 1.35
            p.paragraph_format.space_after = Pt(0)
            parts = item.split("**")
            for i, part in enumerate(parts):
                if part:
                    set_font(p.add_run(part), size=12, bold=(i % 2 == 1))

    def table(self, headers: list[str], rows: list[list[str]], widths: list[float] | None = None, caption: str | None = None, font_size: float = 9.5) -> None:
        if caption:
            self.tab_no += 1
            cp = self.doc.add_paragraph()
            cp.paragraph_format.space_before = Pt(4)
            cp.paragraph_format.keep_with_next = True
            set_font(cp.add_run(f"Таблица {self.tab_no} — {caption}"), size=10.5, italic=True)
        table = self.doc.add_table(rows=1, cols=len(headers))
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        layout = OxmlElement("w:tblLayout")
        layout.set(qn("w:type"), "fixed")
        table._tbl.tblPr.append(layout)
        hdr = table.rows[0]
        tr_pr = hdr._tr.get_or_add_trPr()
        tbl_header = OxmlElement("w:tblHeader")
        tbl_header.set(qn("w:val"), "true")
        tr_pr.append(tbl_header)
        for i, text in enumerate(headers):
            cell = hdr.cells[i]
            shade(cell, "131AD3")
            cell.paragraphs[0].text = ""
            pp = cell.paragraphs[0]
            pp.paragraph_format.line_spacing = 1.0
            set_font(pp.add_run(str(text)), size=font_size, bold=True, color="FFFFFF")
        for row in rows:
            cells = table.add_row().cells
            for i, value in enumerate(row):
                cells[i].paragraphs[0].text = ""
                pp = cells[i].paragraphs[0]
                pp.paragraph_format.line_spacing = 1.0
                set_font(pp.add_run(str(value)), size=font_size)
        if widths:
            for row in table.rows:
                for i, width in enumerate(widths):
                    row.cells[i].width = Cm(width)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def figure(self, path: str, caption: str, width_cm: float = 15.5) -> None:
        fpath = Path(path)
        if not fpath.exists():
            print("missing image", fpath)
            return
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(str(fpath), width=Cm(width_cm))
        self.fig_no += 1
        cp = self.doc.add_paragraph()
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cp.paragraph_format.space_after = Pt(6)
        set_font(cp.add_run(f"Рисунок {self.fig_no} — {caption}"), size=10.5, italic=True)


def build() -> None:
    data = json.loads((DOCS / "demo-output.json").read_text(encoding="utf-8"))
    metrics = data.get("metrics", {})
    n = Note()

    n.h1("ВВЕДЕНИЕ")
    n.p(
        "Современные блог-платформы накапливают большие объёмы публикаций и событий активности "
        "читателей. Лента, построенная только по хронологии или популярности, не учитывает, что "
        "интересы конкретного читателя меняются во времени: одни темы усиливаются, другие угасают. "
        "Актуальной является задача выявления и прогнозирования персональных тематических трендов, "
        "которая позволяет платформе подбирать публикации, соответствующие будущим интересам "
        "пользователя, а не только прошлым."
    )
    n.p(
        "Цель курсовой работы — разработать и реализовать отдельный сервис прогнозирования "
        "тематических трендов интересов читателя блога Orbita на основе факторного анализа и "
        "аппарата нечёткой логики, интегрируемый с существующей блог-платформой."
    )
    n.p("Для достижения цели решаются следующие задачи:")
    n.bullets(
        [
            "выполнить анализ предметной области и обосновать применение методов тематического "
            "моделирования, факторного анализа и нечёткого вывода;",
            "спроектировать архитектуру сервиса, инфологическую модель данных и REST-контракт "
            "интеграции с блогом;",
            "реализовать приём активности, подготовку текста и корпус, тематический и факторный "
            "анализ, нечёткий вывод Мамдани, отчётность и администрирование;",
            "адаптировать сервис к реальной блог-платформе Orbita: чтение публикаций из её базы "
            "без права записи, импорт существующих лайков и закладок, выдача рекомендаций;",
            "проверить работоспособность сквозного сценария «активность → корпус → темы → факторы → "
            "нечёткий вывод → портрет интересов» на демонстрационном наборе данных.",
        ]
    )
    n.p(
        "Объект исследования — процесс формирования персональных рекомендаций в блог-платформе; "
        "предмет — методы выявления и прогнозирования тематических трендов интересов читателя. "
        "Технический стек: Python 3.11+, FastAPI, Uvicorn, SQLAlchemy, Alembic, PostgreSQL 16 "
        "(локально допускается SQLite), scikit-learn, scikit-fuzzy, NumPy, pandas, pymorphy3, "
        "ReportLab, Jinja2, Docker."
    )

    n.h1("1. АНАЛИЗ ПРЕДМЕТНОЙ ОБЛАСТИ И ПОСТАНОВКА ЗАДАЧИ")
    n.p(
        "Источником данных служит сам блог: идентификаторы публикаций, прочитанных и оценённых "
        "пользователем, история активности и тексты публикаций. Внешние сайты и поисковые системы "
        "не используются, поэтому этап сбора данных сводится к выборке текстов по идентификаторам."
        "Результат носит персональный и рекомендательный характер и не проходит обязательную "
        "экспертную верификацию; качество обеспечивается настройками администратора — параметрами "
        "факторной модели, лингвистическими переменными, базой правил и коэффициентом "
        "диверсификации."
    )
    n.p(
        "Метод решения состоит из двух крупных этапов. На первом очищенные тексты публикаций "
        "кластеризуются в темы, по активности пользователя строятся ряды интереса «тема × интервал», "
        "а факторный анализ сжимает многомерную тематическую динамику в небольшое число факторов — "
        "направлений интереса. На втором значения факторов описываются лингвистическими "
        "переменными, продукционные правила и алгоритм Мамдани формируют оценку силы тренда и "
        "уверенность, после чего темы ранжируются с учётом коэффициента диверсификации."
    )
    n.p(
        "Ограничения постановки: период анализа — от одной недели до года; для устойчивого профиля "
        "требуется не менее 30 публикаций в корпусе; при недостаточном объёме данных система "
        "возвращает признак недостаточности вместо прогноза; тема включается в анализ, если на неё "
        "приходится не менее трёх публикаций; прогноз рассчитывается на горизонт от одного до шести "
        "интервалов."
    )

    n.h1("2. ТРЕБОВАНИЯ К СИСТЕМЕ")
    n.p(
        "В соответствии с техническим заданием система должна обеспечивать приём событий "
        "активности, извлечение текстов публикаций, предобработку текста и построение персонального "
        "корпуса, выделение тем и рядов интереса, факторный анализ, нечёткий логический вывод, "
        "формирование портрета интересов, визуализацию и отчётность, администрирование «рецепта» "
        "расчёта, правил и журнала событий."
    )
    n.table(
        ["Группа требований", "Реализация в проекте"],
        [
            ["Приём активности", "POST /api/v1/activity; события view/like; проверка ссылок; идемпотентность по SHA-256; 202 Accepted"],
            ["Подготовка текста и корпус", "Очистка markdown/HTML, стоп-слова, лемматизация pymorphy3; CLEANING_VERSION=1.1; персональный корпус за период"],
            ["Тематический анализ", "TF-IDF + KMeans; не менее 3 публикаций на тему; объединение малых кластеров; ряды интереса по интервалам day/week/month"],
            ["Факторный анализ", "PCA и principal axis factoring; вращение Varimax/none; нагрузки, доли объяснённой дисперсии; сохранение модели"],
            ["Нечёткий вывод", "Треугольные и трапециевидные функции; правила с весами; Мамдани; дефаззификация центром тяжести; уверенность"],
            ["Визуализация и отчётность", "GET /topics/{user_id}; PDF/HTML-отчёт; рекомендации в виде тем и весов"],
            ["Администрирование", "Рецепт, переменные и термы, версии базы правил с откатом, журнал, CSV, метрики"],
            ["Кэш и очередь", "Кэш профилей в памяти по версии рецепта; таблица background_jobs; pg_advisory_lock; rate limit"],
            ["Интеграция с блогом", "REST/JSON, API-ключи сервисной и административной учётных записей; чтение SQLite Orbita в режиме mode=ro"],
            ["Контейнеризация", "Dockerfile python:3.11-slim; docker-compose с PostgreSQL 16; Alembic"],
        ],
        widths=[4.6, 11.4],
        caption="Соответствие требований ТЗ и реализации",
    )

    n.h1("3. АРХИТЕКТУРА И ИНФОЛОГИЧЕСКАЯ МОДЕЛЬ")
    n.p(
        "Сервис развёртывается как отдельный контейнер рядом с платформой блога. Логически в нём "
        "выделены самостоятельные сервисы: приёма активности, подготовки текста и корпуса, "
        "тематического анализа, факторного анализа, нечёткого вывода, визуализации и отчётности, "
        "администрирования. Каждый из них реализован отдельным модулем пакета app/services с "
        "чистыми функциями и может быть вынесен в отдельный процесс без изменения расчётного кода."
    )
    n.figure(str(DOCS / "diagrams" / "0_архитектура.png"), "Проектная архитектура системы", 15.5)
    n.p(
        "Основной сценарий начинается с события активности. API-шлюз проверяет ключ и ограничение "
        "частоты, валидирует ссылки на пользователя и публикацию, сохраняет событие и ставит задачу "
        "обновления корпуса в таблицу заданий. Фоновый обработчик строит корпус, затем по запросу "
        "POST /forecast выполняет кластеризацию, факторный анализ и нечёткий вывод. Результат "
        "сохраняется в таблицах forecasts и interest_profiles и становится доступен через "
        "GET /profile/{user_id}; платформа забирает темы и веса через GET /topics/{user_id}."
    )
    n.figure(str(DOCS / "diagrams" / "3_диаграмма_последовательности.png"), "Сценарий формирования персонального профиля", 15.5)
    n.p(
        "Инфологическая модель включает шестнадцать сущностей предметной области и три служебные "
        "таблицы. К предметным относятся users, posts, activity_events, corpora, corpus_posts, "
        "topics, post_topics, topic_series, factor_models, factors, ling_vars, terms, rule_bases, "
        "rules, forecasts, interest_profiles. Служебные таблицы background_jobs, event_log и "
        "config_versions реализуют внутреннюю очередь, журнал и версионирование настроек без "
        "внешнего брокера сообщений."
    )
    n.figure(str(DOCS / "diagrams" / "7_инфологическая_модель.png"), "Инфологическая модель данных", 15.5)
    n.table(
        ["Сущность", "Назначение", "Ключевые атрибуты"],
        [
            ["users", "учётные записи читателей и администраторов", "id, login, role"],
            ["posts", "публикации блога (локальное зеркало)", "id, author_id, title, body_md, category, published_at, source"],
            ["activity_events", "события просмотров и лайков", "id, user_id, post_id, kind, occurred_at, event_uid (unique)"],
            ["corpora / corpus_posts", "персональные корпуса и очищенные тексты", "period_from, period_to, size, cleaning_version, lemmas"],
            ["topics / post_topics", "темы корпуса и веса принадлежности", "name, keywords, post_count, weight"],
            ["topic_series", "ряды интереса по интервалам", "topic_id, interval_label, value"],
            ["factor_models / factors", "рецепт и результаты факторного анализа", "method, n_factors, rotation, diversity, variance_share, loadings, run_id"],
            ["ling_vars / terms", "лингвистические переменные и функции принадлежности", "code, range_min, range_max, mf_type, params"],
            ["rule_bases / rules", "версии базы правил", "version, is_active, antecedent, consequent, weight"],
            ["forecasts", "прогнозы по темам", "run_id, topic_id, model_id, horizon, value, confidence, direction"],
            ["interest_profiles", "портреты интересов", "run_id, user_id, forecast_id, status, stability, payload"],
            ["background_jobs", "очередь фоновых задач", "kind, status, payload, result, error, attempts"],
            ["event_log", "журнал событий", "level, event, user_id, message, details"],
            ["config_versions", "снимки настроек переменных для отката", "kind, version, note, payload"],
        ],
        widths=[3.9, 5.4, 6.7],
        caption="Сущности базы данных",
        font_size=8.8,
    )

    n.h1("4. АЛГОРИТМЫ РАСЧЁТА")
    n.h2("4.1. Подготовка текста и персональный корпус")
    n.p(
        "Функция strip_markdown удаляет блоки кода, inline-код, HTML-теги, markdown-ссылки и "
        "изображения (оставляя их текст), URL, разделители таблиц, маркеры заголовков, цитат, "
        "списков и выделений. Затем выполняется токенизация регулярным выражением, фильтрация "
        "русских и английских стоп-слов и служебных токенов, лемматизация pymorphy3 с кэшированием. "
        "Версия правил очистки хранится в поле cleaning_version: при изменении правил создаётся "
        "новый корпус, а ранее сохранённые корпуса не искажаются. Период ограничен 365 днями и "
        "снизу — одной неделей; в корпус входят уникальные публикации, по которым были события."
    )
    n.h2("4.2. Тематический анализ и ряды интереса")
    n.p(
        "Корпус представляется матрицей TF-IDF по леммам (до 4000 признаков, sublinear_tf). Число "
        "кластеров выбирается по объёму корпуса: k = min(max(2, n/8 + 2), 8, n/3). KMeans с "
        "фиксированным random_state=42 группирует публикации; кластеры менее чем с тремя "
        "публикациями последовательно присоединяются к ближайшему устойчивому центру по косинусной "
        "близости. Если устойчивых тем осталось менее двух, формируется признак недостаточности "
        "данных. Ключевые слова темы — топ-5 термов TF-IDF-центроида; вес публикации в теме — "
        "косинусная близость к центру (0.05–1). Ряд интереса по теме и интервалу (день, неделя, "
        "месяц) равен сумме весов публикаций по событиям, причём просмотр имеет вес 1.0, а лайк — "
        "2.2."
    )
    n.h2("4.3. Факторный анализ")
    n.p(
        "Матрица «тема × интервал» стандартизуется по каждой теме; константные ряды дают нулевую "
        "дисперсию. Применяются два метода: метод главных компонент (PCA) и principal axis "
        "factoring (FactorAnalysis) с числом факторов k = min(n_factors, число тем, число "
        "интервалов − 1). При вращении Varimax ортогональная матрица вращения находится итеративно "
        "через SVD; ею же поворачиваются факторные оценки, а знак фактора выбирается так, чтобы "
        "сумма нагрузок была положительной. Доля объяснённой дисперсии фактора вычисляется как "
        "отношение дисперсии его оценок к суммарной дисперсии стандартизованных тем, поэтому сумма "
        "долей отражает долю объяснённой части, а не равна единице. Параметры рецепта и результаты "
        "сохраняются для воспроизводимости."
    )
    n.h2("4.4. Нечёткий вывод Мамдани")
    n.p(
        "Значения факторов описываются лингвистическими переменными. Для каждого фактора "
        "рассчитываются три входа: динамика (нормированный наклон оценок фактора в диапазоне "
        "[−1; 1]), устойчивость (коэффициент детерминации R² линейного тренда ряда оценок) и "
        "интенсивность (среднее абсолютное значение оценок, нормированное на максимум по факторам). "
        "Выходная переменная «сила тренда» задаётся на диапазоне [0; 100]."
    )
    n.table(
        ["Переменная", "Диапазон", "Термы", "Типы функций"],
        [
            ["growth — динамика фактора", "[-1; 1]", "падение, стабильность, рост", "trap, tri, trap"],
            ["stability — устойчивость", "[0; 1]", "низкая, средняя, высокая", "trap, tri, trap"],
            ["activity — интенсивность", "[0; 1]", "низкая, средняя, высокая", "tri, tri, tri"],
            ["trend_power — сила тренда", "[0; 100]", "слабый, умеренный, сильный, очень сильный", "trap, tri, tri, trap"],
        ],
        widths=[4.8, 2.2, 5.2, 3.8],
        caption="Лингвистические переменные по умолчанию",
        font_size=9,
    )
    n.p(
        "База правил содержит 15 продукционных правил с весами; условия в антецеденте соединяются "
        "операцией AND. Сила срабатывания правила равна минимуму степеней принадлежности условий, "
        "умноженному на вес правила. Выходные термы усекаются по силе срабатывания и объединяются "
        "операцией max; дефаззификация выполняется методом центра тяжести (skfuzzy.defuzz с типом "
        "centroid). Степень уверенности вычисляется как 0.75 × максимальная сила срабатывания + "
        "0.25 × нормированная поддержка трёх наибольших сил срабатывания. Если ни одно правило не сработало, "
        "возвращается нейтральная оценка 50 с уверенностью 0."
    )
    n.table(
        ["Условие (фрагмент)", "Следствие", "Вес"],
        [
            ["growth=рост AND stability=высокая AND activity=высокая", "trend_power=очень сильный", "1.00"],
            ["growth=рост AND stability=средняя", "trend_power=сильный", "0.85"],
            ["growth=рост AND activity=высокая", "trend_power=очень сильный", "1.00"],
            ["growth=стабильность AND stability=высокая", "trend_power=умеренный", "0.90"],
            ["growth=стабильность AND activity=низкая", "trend_power=слабый", "0.85"],
            ["growth=падение AND stability=высокая", "trend_power=слабый", "0.85"],
            ["growth=падение AND activity=низкая", "trend_power=слабый", "0.95"],
        ],
        widths=[8.2, 5.6, 1.8],
        caption="Фрагмент базы продукционных правил",
        font_size=9,
    )
    n.h2("4.5. Агрегация по темам и коэффициент диверсификации")
    n.p(
        "Оценка силы тренда темы и уверенность получаются взвешиванием оценок факторов по модулям "
        "факторных нагрузок темы. Направление изменения (рост, снижение, стабильно) и процент "
        "изменения определяются по наклону ряда интереса темы; прогнозное значение на горизонте h "
        "корректирует оценку тренда на ограниченное относительное изменение. Для предотвращения "
        "концентрации портрета на одной теме доля последних интервалов и оценка тренда объединяются "
        "в исходный вес, который умножается на (1 − diversity × dominance), где dominance — "
        "отношение доли темы в последних интервалах к максимальной доле. После нормировки веса "
        "задают итоговый ранжированный портрет."
    )

    n.h1("5. ПРОГРАММНАЯ РЕАЛИЗАЦИЯ")
    n.p(
        "Проект организован как самостоятельный репозиторий orbita_trends. Пакет app содержит "
        "конфигурацию, подключение к БД, ORM-модели, Pydantic-схемы, модули безопасности, кэш, "
        "роутеры public/admin и сервисы. Каталог migrations содержит начальную миграцию Alembic "
        "b70a72c8abdd_initial_schema. Скрипты scripts обеспечивают наполнение демо-данных, импорт "
        "из Orbita и сквозной демо-сценарий."
    )
    n.table(
        ["Файл/каталог", "Назначение"],
        [
            ["app/services/activity.py", "приём событий, проверка ссылок, идемпотентность, постановка refresh_corpus"],
            ["app/services/text_prep.py", "очистка markdown/HTML, токенизация, лемматизация"],
            ["app/services/corpus.py", "построение/переиспользование персонального корпуса"],
            ["app/services/topics.py", "TF-IDF + KMeans, объединение малых кластеров, ряды интереса"],
            ["app/services/factor_analysis.py", "PCA/PAF, Varimax, доли дисперсии, нагрузки и оценки"],
            ["app/services/fuzzy_engine.py", "FuzzyEngine: функции принадлежности, правила, Мамдани"],
            ["app/services/forecast.py", "оркестрация конвейера, диверсификация, портрет, рекомендации"],
            ["app/services/reporting.py", "HTML (Jinja2) и PDF (ReportLab) отчёты"],
            ["app/services/jobs.py", "очередь background_jobs, фоновый worker, восстановление задач"],
            ["app/services/admin.py", "рецепт, переменные/термы, версии правил, журнал"],
            ["app/services/orbita.py", "read-only коннектор SQLite-базы Orbita"],
            ["app/routers/public.py, admin.py", "REST-контракт API v1"],
            ["scripts/seed_demo.py", "детерминированный демо-набор: 64 синтетических + 6 реальных постов, 10 недель активности"],
            ["scripts/import_orbita.py", "импорт пользователей, публикаций, лайков, закладок и комментариев Orbita"],
            ["scripts/demo_scenario.py", "сквозная проверка API и сохранение артефактов в docs/"],
        ],
        widths=[5.4, 10.6],
        caption="Структура программного проекта",
        font_size=9,
    )
    n.p(
        "Фоновые задачи хранятся в таблице background_jobs со статусами queued, running, done и "
        "failed; worker запускается в lifespan приложения, а при перезапуске сервиса задачи в "
        "состоянии running возвращаются в очередь. Кэш профилей — словарь в памяти процесса с TTL "
        "60 секунд и версией, которая увеличивается при изменении рецепта, переменных или правил; "
        "поступление нового события сбрасывает кэш пользователя. Для PostgreSQL пересчёт одного "
        "пользователя защищён сессионной блокировкой pg_advisory_lock; ограничение частоты запросов "
        "реализовано скользящим окном на 60 секунд по ключу сервисной учётной записи. Безопасность "
        "обеспечивается API-ключами и проверкой X-User-Id: сервисный ключ может читать только "
        "профиль указанного пользователя, административный — настраивать систему и видеть все "
        "профили."
    )

    n.h1("6. ИНТЕГРАЦИЯ С БЛОГ-ПЛАТФОРМОЙ ORBITA")
    n.p(
        "Коннектор OrbitaSource открывает базу orbita_course_work/backend/orbita.db через SQLite "
        "URI с параметром mode=ro и никогда не выполняет запись в файл блога. Поля таблицы posts "
        "(id, author_id, title, content_text или content_html, category, status, published_at) "
        "отображаются в локальное зеркало; пользователи переносятся из users. При первом обращении "
        "к отсутствующему post_id или user_id запись дочитывается из Orbita и сохраняется в "
        "локальной базе. Скрипт import_orbita.py --with-activity дополнительно переносит лайки, "
        "закладки и комментарии Orbita, преобразуя их в события активности с сохранением временных "
        "меток и идемпотентностью по event_uid."
    )
    n.p(
        "Платформа Orbita отправляет события при просмотре статьи и установке лайка на "
        "POST /api/v1/activity с заголовками X-API-Key и X-User-Id, затем запрашивает расчёт "
        "POST /api/v1/forecast. Рекомендации забираются через GET /api/v1/topics/{user_id} в виде "
        "перечня тем и весов, а отчёт пользователя — через GET /api/v1/profile/{user_id}/report. "
        "В текущей базе Orbita содержится 6 публикаций и 2 пользователя; после импорта активности "
        "у пользователя reader корпус содержит 3 публикации, и сервис корректно возвращает признак "
        "insufficient_data (требуется не менее 30 публикаций). Для демонстрации полного цикла "
        "seed_demo.py создаёт 64 тематических публикации и 10 недель активности, при этом реальные "
        "публикации Orbita также включаются в корпус."
    )

    n.h1("7. РЕЗУЛЬТАТЫ ПРОВЕРКИ")
    n.p(
        "Сквозной сценарий выполнен на пользователе 2 (reader): обработано 54 публикации за 10 "
        "недельных интервалов (2026-10-05 — 2026-12-12), выделено 8 тем и 3 фактора, объяснённая "
        "дисперсия составила 0.772, устойчивость профиля — 0.3286. Повторная отправка того же "
        "события вернула duplicate=true без создания новой записи; смена рецепта через "
        "административный API привела к автоматическому пересчёту профиля (ответ 202 на GET "
        "профиля и фоновая задача пересчёта)."
    )
    n.figure(str(DOCS / "images" / "demo-report-page1.png"), "Первая страница PDF-отчёта пользователя", 14.5)
    n.table(
        ["Показатель", "Значение"],
        [
            ["Объём корпуса", f"{metrics.get('corpus_size', 54)} публикаций"],
            ["Число интервалов", f"{metrics.get('intervals_count', 10)} (шаг week)"],
            ["Число тем / факторов", f"{metrics.get('topics_count', 8)} / {metrics.get('factors_count', 3)}"],
            ["Объяснённая дисперсия", f"{metrics.get('explained_variance', 0.772)}"],
            ["Устойчивость профиля", f"{data.get('stability')}"],
            ["Ведущая тема", f"{data.get('summary', {}).get('top_topic_name')} (вес {data.get('summary', {}).get('top_topic_weight')})"],
            ["PDF-отчёт", "2 страницы, 54,7 КБ, кириллица корректна"],
        ],
        widths=[6.0, 10.0],
        caption="Метрики демонстрационного расчёта",
        font_size=9.5,
    )
    n.table(
        ["Проверка", "Результат"],
        [
            ["Аутентификация: запрос без X-API-Key", "401"],
            ["Доступ к чужому профилю сервисным ключом", "403"],
            ["Идемпотентность события активности", "202, duplicate=true, event_id совпадает"],
            ["Смена рецепта (PUT /admin/settings/recipe)", "200, новый id рецепта; GET профиля → 202, затем 200 с новыми факторами"],
            ["Версионирование и откат переменных", "PUT создаёт версию; rollback возвращает прежнее имя переменной"],
            ["База правил: создание и откат", "201 версия 2; rollback активирует версию 1; неизвестный терм → 422"],
            ["Импорт реальной Orbita (6 постов)", "insufficient_data, corpus_size=3, required_posts=30"],
            ["Alembic upgrade head на пустой БД", "создано 20 таблиц, миграция b70a72c8abdd"],
            ["docker compose config", "валидная конфигурация PostgreSQL 16 + trends"],
        ],
        widths=[7.4, 8.6],
        caption="Результаты проверки требований",
        font_size=9,
    )

    n.h1("ЗАКЛЮЧЕНИЕ")
    n.p(
        "В ходе курсовой работы разработан отдельный сервис прогнозирования персональных "
        "тематических трендов блога Orbita. Реализован полный конвейер: приём и идемпотентное "
        "сохранение событий активности, очистка и лемматизация текстов, персональный корпус с "
        "версионированием очистки, кластеризация TF-IDF + KMeans, ряды интереса, факторный анализ "
        "PCA/PAF с вращением Varimax, нечёткий вывод Мамдани с треугольными и трапециевидными "
        "функциями принадлежности, коэффициент диверсификации, портрет интересов, рекомендации и "
        "PDF/HTML-отчёты. Сервис интегрирован с существующей базой Orbita в режиме только чтения и "
        "обеспечивает разграничение доступа по API-ключам, фоновую очередь без внешнего брокера, "
        "кэширование по версии рецепта, блокировку пересчёта и ограничение частоты запросов."
    )
    n.p(
        "Направления дальнейшего развития: подключение потоковой отдачи LLM-пояснений к прогнозу, "
        "расширение набора нечётких правил с автоматической настройкой параметров по истории "
        "оценок пользователя, добавление визуальных диаграмм в веб-интерфейс и вынос расчётных "
        "сервисов в отдельные контейнеры при росте нагрузки."
    )

    n.h1("СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ")
    n.bullets(
        [
            "Техническое задание «Разработка системы прогнозирования тематических трендов на основе "
            "факторного анализа и аппарата нечёткой логики» (файл СИИ1ТЗ_Пруидзе_И.К.docx).",
            "Комплект диаграмм проекта информационной системы (файл СИИ2Диаграммы_Пруидзе_И.К.docx).",
            "Scikit-learn: Machine Learning in Python. Documentation — https://scikit-learn.org/stable/.",
            "scikit-fuzzy: Fuzzy Logic Toolbox for Python — https://scikit-fuzzy.readthedocs.io/.",
            "FastAPI Documentation — https://fastapi.tiangolo.com/.",
            "SQLAlchemy 2.0 Documentation — https://docs.sqlalchemy.org/en/20/.",
            "Alembic Documentation — https://alembic.sqlalchemy.org/.",
            "pymorphy3 — морфологический анализатор русского языка — https://github.com/no-plagiarism/pymorphy3.",
            "PostgreSQL 16 Documentation — https://www.postgresql.org/docs/16/.",
            "Документация проекта Orbita Trends: README.md, docs/architecture.md, docs/api.md, "
            "docs/orbita-integration.md, docs/verification.md.",
        ]
    )

    out_repo = DOCS / FILENAME
    n.doc.save(out_repo)
    out_course = KPOcw / FILENAME
    shutil.copyfile(out_repo, out_course)
    print("saved", out_repo, out_repo.stat().st_size)
    print("saved", out_course)


if __name__ == "__main__":
    build()
