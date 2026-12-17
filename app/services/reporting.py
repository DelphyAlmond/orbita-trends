"""Visualization data, HTML/PDF user report."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from jinja2 import Template
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "templates" / "report.html"

DIRECTION_LABELS = {"up": "рост", "down": "снижение", "stable": "стабильно"}


def _font_paths() -> tuple[str, str]:
    candidates_regular = [
        BASE_DIR / "assets" / "fonts" / "DejaVuSans.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
    ]
    candidates_bold = [
        BASE_DIR / "assets" / "fonts" / "DejaVuSans-Bold.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
    ]
    regular = next((str(p) for p in candidates_regular if p.exists()), None)
    bold = next((str(p) for p in candidates_bold if p.exists()), None)
    if regular is None:
        raise RuntimeError("Не найден шрифт с кириллицей для генерации PDF")
    return regular, bold or regular


def _ensure_fonts() -> tuple[str, str]:
    regular, bold = _font_paths()
    if "TrendsSans" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("TrendsSans", regular))
    if "TrendsSansBold" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("TrendsSansBold", bold))
    return "TrendsSans", "TrendsSansBold"


def render_report_html(payload: dict) -> str:
    template = Template(TEMPLATE_PATH.read_text(encoding="utf-8"))
    topics = payload.get("topics") or []
    max_weight = max((t.get("weight", 0) for t in topics), default=1.0) or 1.0
    return template.render(
        payload=payload,
        topics=topics,
        factors=payload.get("factors") or [],
        model=payload.get("model") or {},
        corpus=payload.get("corpus") or {},
        period=payload.get("period") or {},
        summary=payload.get("summary") or {},
        recommendations=payload.get("recommendations") or {},
        max_weight=max_weight,
        direction_labels=DIRECTION_LABELS,
    )


def build_report_pdf(payload: dict) -> bytes:
    font, font_bold = _ensure_fonts()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title="Портрет интересов Orbita Trends",
        author="Orbita Trends",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TrendsTitle", parent=styles["Title"], fontName=font_bold, fontSize=18, leading=22
    )
    h2 = ParagraphStyle(
        "TrendsH2", parent=styles["Heading2"], fontName=font_bold, fontSize=13, leading=16,
        spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#131AD3"),
    )
    body = ParagraphStyle("TrendsBody", parent=styles["BodyText"], fontName=font, fontSize=9.5, leading=13)
    small = ParagraphStyle("TrendsSmall", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#555555"))
    cell = ParagraphStyle("TrendsCell", parent=body, fontSize=8, leading=10)
    cell_bold = ParagraphStyle("TrendsCellBold", parent=cell, fontName=font_bold)

    story = []
    story.append(Paragraph("Orbita Trends — портрет интересов", title_style))
    story.append(
        Paragraph(
            f"Пользователь: <b>{payload.get('user_id')}</b> · Период: "
            f"{(payload.get('period') or {}).get('from', '')[:10]} — {(payload.get('period') or {}).get('to', '')[:10]} · "
            f"Публикаций в корпусе: <b>{payload.get('corpus', {}).get('size')}</b>",
            body,
        )
    )
    model = payload.get("model") or {}
    metrics = payload.get("metrics") or {}
    story.append(
        Paragraph(
            f"Метод: {model.get('method')} · факторов: {model.get('n_factors')} · вращение: "
            f"{model.get('rotation')} · горизонт: {model.get('horizon')} интервалов · "
            f"объяснённая дисперсия: {metrics.get('explained_variance')} · "
            f"устойчивость профиля: {payload.get('stability')}",
            body,
        )
    )
    story.append(Spacer(1, 6))

    story.append(Paragraph("1. Тематическая структура и прогноз", h2))
    header = [
        Paragraph(x, cell_bold)
        for x in ["Тема", "Вес", "Тренд", "Увер.", "Устойч.", "Напр.", "Δ, %"]
    ]
    rows = [header]
    for t in payload.get("topics") or []:
        rows.append(
            [
                Paragraph(str(t.get("name", "")), cell),
                Paragraph(f"{t.get('weight', 0):.3f}", cell),
                Paragraph(f"{t.get('trend_score', 0):.1f}", cell),
                Paragraph(f"{t.get('confidence', 0):.2f}", cell),
                Paragraph(f"{t.get('stability', 0):.2f}", cell),
                Paragraph(DIRECTION_LABELS.get(t.get("direction"), str(t.get("direction", ""))), cell),
                Paragraph(f"{t.get('projected_change_pct', 0):+.1f}", cell),
            ]
        )
    table = Table(rows, colWidths=[5.8 * cm, 1.3 * cm, 1.4 * cm, 1.5 * cm, 1.7 * cm, 1.5 * cm, 1.8 * cm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#131AD3")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#BBBBBB")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#F7F8FF"), colors.white]),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 4))
    story.append(
        Paragraph(
            "Вес темы учитывает долю интереса в последних интервалах и силу тренда с поправкой на "
            "коэффициент диверсификации; направление определяется по наклону ряда интереса.",
            small,
        )
    )

    story.append(Paragraph("2. Факторная модель", h2))
    f_header = [Paragraph(x, cell_bold) for x in ["Фактор", "Доля", "Тренд", "Динам.", "Устойч.", "Интерпретация"]]
    f_rows = [f_header]
    for f in payload.get("factors") or []:
        f_rows.append(
            [
                Paragraph(str(f.get("code")), cell),
                Paragraph(f"{f.get('variance_share', 0):.3f}", cell),
                Paragraph(f"{f.get('trend_score', 0):.1f}", cell),
                Paragraph(f"{f.get('dynamics', 0):+.2f}", cell),
                Paragraph(f"{f.get('stability', 0):.2f}", cell),
                Paragraph(str(f.get("interpretation", ""))[:160], cell),
            ]
        )
    ftable = Table(f_rows, colWidths=[1.6 * cm, 1.4 * cm, 1.4 * cm, 1.6 * cm, 1.7 * cm, 7.0 * cm], repeatRows=1)
    ftable.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#5B68FF")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#BBBBBB")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#F7F8FF"), colors.white]),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(ftable)

    story.append(Paragraph("3. Рекомендации платформе блога", h2))
    recs = payload.get("recommendations") or {}
    for item in (recs.get("topics") or [])[:8]:
        story.append(
            Paragraph(
                f"• Тема «{item.get('name')}» — вес {item.get('weight'):.3f}",
                body,
            )
        )
    posts = recs.get("posts") or []
    if posts:
        story.append(Spacer(1, 3))
        story.append(Paragraph("Непрочитанные публикации, соответствующие интересам:", body))
        for p in posts[:8]:
            story.append(
                Paragraph(f"• #{p.get('post_id')} {p.get('title')} (релевантность {p.get('score'):.3f})", small)
            )

    story.append(Paragraph("4. Методика расчёта", h2))
    story.append(
        Paragraph(
            "Тексты публикаций очищаются от markdown-разметки и HTML, токенизируются и лемматизируются "
            "(pymorphy3). Персональный корпус (не менее 30 публикаций) кластеризуется методом TF-IDF + KMeans; "
            "темы с числом публикаций менее трёх объединяются с ближайшими устойчивыми темами. По рядам "
            "интереса «тема × интервал» выполняется факторный анализ (PCA или principal axis factoring) с "
            "вращением Varimax; факторы описываются лингвистическими переменными «динамика», «устойчивость», "
            "«интенсивность», а продукционные правила с весами и алгоритм Мамдани с дефаззификацией центром "
            "тяжести формируют оценку силы тренда и уверенность. Итоговый вес темы снижается поправкой "
            "диверсификации при доминировании в последних интервалах.",
            small,
        )
    )
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            f"Отчёт сформирован автоматически сервисом Orbita Trends · run_id: {payload.get('run_id')}",
            small,
        )
    )
    doc.build(story)
    return buffer.getvalue()
