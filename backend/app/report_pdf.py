from io import BytesIO
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
    KeepTogether,
)


def _text(value, fallback='-'):
    if value is None or value == '':
        return fallback
    return str(value)


def _date(value):
    if value is None:
        return '-'
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%d %H:%M')
    text = str(value)
    return text.replace('T', ' ')[:16]


def _pct(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return '-'
    if 0 <= v <= 1:
        v *= 100
    return f'{v:.1f}%'


def _table(rows, widths=None, header=True):
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0, hAlign='LEFT')
    style = [
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#DDE7E1')),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
    ]
    if header:
        style += [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E9F6EF')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#173D2B')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ]
    for row in range(1 if header else 0, len(rows)):
        if row % 2 == 0:
            style.append(('BACKGROUND', (0, row), (-1, row), colors.HexColor('#F8FBF9')))
    table.setStyle(TableStyle(style))
    return table


def build_farmer_report_pdf(data):
    """Create a downloadable FarmGuardAI farmer report and return PDF bytes."""
    out = BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=17 * mm,
        title='FarmGuardAI Farmer Health Report',
        author='FarmGuardAI',
    )

    styles = getSampleStyleSheet()
    title = ParagraphStyle(
        'FGTitle', parent=styles['Title'], fontName='Helvetica-Bold',
        fontSize=19, leading=23, textColor=colors.HexColor('#173D2B'), alignment=TA_CENTER,
        spaceAfter=6,
    )
    subtitle = ParagraphStyle(
        'FGSubtitle', parent=styles['Normal'], fontSize=9, leading=13,
        textColor=colors.HexColor('#617268'), alignment=TA_CENTER, spaceAfter=12,
    )
    h2 = ParagraphStyle(
        'FGH2', parent=styles['Heading2'], fontName='Helvetica-Bold', fontSize=12,
        leading=15, textColor=colors.HexColor('#237E53'), spaceBefore=10, spaceAfter=7,
    )
    body = ParagraphStyle(
        'FGBody', parent=styles['BodyText'], fontSize=8.5, leading=12,
        textColor=colors.HexColor('#253B30'),
    )
    small = ParagraphStyle(
        'FGSmall', parent=styles['BodyText'], fontSize=7.5, leading=10,
        textColor=colors.HexColor('#66776D'),
    )

    story = [
        Paragraph('FarmGuardAI - Farmer Health Report', title),
        Paragraph('AI-assisted cattle and buffalo health monitoring', subtitle),
    ]

    farmer = data.get('farmer') or {}
    summary = data.get('summary') or {}
    info_rows = [
        ['Farmer', _text(farmer.get('name')), 'Email', _text(farmer.get('email'))],
        ['Generated', _date(data.get('generated_at')), 'Report scope', 'Farmer-owned records'],
    ]
    story.append(_table(info_rows, widths=[27*mm, 61*mm, 27*mm, 61*mm], header=False))
    story.append(Spacer(1, 8))

    story.append(Paragraph('Summary', h2))
    summary_rows = [
        ['Animals', 'AI predictions', 'Alerts', 'Vet cases'],
        [
            _text(summary.get('total_animals', 0)),
            _text(summary.get('total_predictions', 0)),
            _text(summary.get('total_alerts', 0)),
            _text(summary.get('total_cases', 0)),
        ],
    ]
    story.append(_table(summary_rows, widths=[44*mm]*4))

    story.append(Paragraph('Prediction Distribution', h2))
    pred_dist = data.get('prediction_distribution') or []
    rows = [['Prediction', 'Count']] + [[_text(x.get('label')), _text(x.get('count', 0))] for x in pred_dist]
    if len(rows) == 1:
        rows.append(['No prediction data', '0'])
    story.append(_table(rows, widths=[130*mm, 45*mm]))

    story.append(Paragraph('Alert Severity', h2))
    sev = data.get('alert_severity') or []
    rows = [['Severity', 'Count']] + [[_text(x.get('label')), _text(x.get('count', 0))] for x in sev]
    if len(rows) == 1:
        rows.append(['No alert data', '0'])
    story.append(_table(rows, widths=[130*mm, 45*mm]))

    animals = data.get('animals') or []
    story.append(Paragraph('Animals', h2))
    rows = [['Name', 'Tag', 'Species', 'Breed', 'Gender', 'Status']]
    for a in animals:
        rows.append([
            _text(a.get('name')), _text(a.get('tag_number')), _text(a.get('species')),
            _text(a.get('breed')), _text(a.get('gender')), _text(a.get('status')),
        ])
    if len(rows) == 1:
        rows.append(['No animals', '-', '-', '-', '-', '-'])
    story.append(_table(rows, widths=[34*mm, 29*mm, 25*mm, 39*mm, 24*mm, 24*mm]))

    predictions = data.get('recent_predictions') or []
    story.append(Paragraph('Recent AI Results', h2))
    rows = [['Date', 'Animal', 'Type', 'Result', 'Risk', 'Confidence']]
    for p in predictions:
        rows.append([
            _date(p.get('created_at')), _text(p.get('animal_name')), _text(p.get('type')),
            _text(p.get('prediction')), _text(p.get('risk_level')), _pct(p.get('confidence')),
        ])
    if len(rows) == 1:
        rows.append(['-', 'No AI results', '-', '-', '-', '-'])
    story.append(_table(rows, widths=[31*mm, 31*mm, 29*mm, 40*mm, 22*mm, 22*mm]))

    alerts = data.get('recent_alerts') or []
    story.append(Paragraph('Recent Alerts', h2))
    rows = [['Date', 'Severity', 'Title', 'Status']]
    for a in alerts:
        rows.append([_date(a.get('created_at')), _text(a.get('severity')), _text(a.get('title')), _text(a.get('status'))])
    if len(rows) == 1:
        rows.append(['-', '-', 'No alerts', '-'])
    story.append(_table(rows, widths=[36*mm, 27*mm, 85*mm, 27*mm]))

    cases = data.get('recent_cases') or []
    story.append(Paragraph('Veterinary Cases', h2))
    rows = [['Date', 'Animal', 'AI label', 'Severity', 'Status']]
    for c in cases:
        rows.append([
            _date(c.get('created_at')), _text(c.get('animal_name')), _text(c.get('suspected_label')),
            _text(c.get('severity')), _text(c.get('status')),
        ])
    if len(rows) == 1:
        rows.append(['-', 'No cases', '-', '-', '-'])
    story.append(_table(rows, widths=[33*mm, 34*mm, 56*mm, 25*mm, 27*mm]))

    story.append(Spacer(1, 10))
    story.append(KeepTogether([
        Paragraph('Important', h2),
        Paragraph(
            'FarmGuardAI is a decision-support system. AI outputs are not a veterinary diagnosis. '
            'The Stage-1 health screening model is based on synthetic engineering bootstrap data and is not clinically validated. '
            'Disease confirmation should be performed by a qualified veterinarian.',
            body,
        ),
        Spacer(1, 5),
        Paragraph('Generated by FarmGuardAI. Exact private coordinates are intentionally excluded from this farmer report.', small),
    ]))

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 7)
        canvas.setFillColor(colors.HexColor('#738278'))
        canvas.drawString(15 * mm, 9 * mm, 'FarmGuardAI - Decision-support report')
        canvas.drawRightString(A4[0] - 15 * mm, 9 * mm, f'Page {_doc.page}')
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()
