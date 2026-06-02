"""
RH Control — utils/gerar_holerite.py
Holerite CLT completo com layout profissional (ReportLab).
Paleta: Verde #3A6B35 principal | Vinho #7A1F2E secundário
"""

import io, os, calendar
from datetime import datetime, date
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.platypus import (SimpleDocTemplate, Table, TableStyle,
                                 Paragraph, Spacer, HRFlowable)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT

W, H = A4

# ── Paleta ─────────────────────────────────────────────────
VERDE       = colors.HexColor('#3A6B35')
VERDE_ESC   = colors.HexColor('#1E3D1A')
VERDE_MED   = colors.HexColor('#5A8F4E')
VERDE_PALE  = colors.HexColor('#C8DFC0')
VERDE_BG    = colors.HexColor('#EFF5EC')
VINHO       = colors.HexColor('#7A1F2E')
VINHO_MED   = colors.HexColor('#A83248')
VINHO_PALE  = colors.HexColor('#F5E0E4')
CREME       = colors.HexColor('#E8E2D0')
BG          = colors.HexColor('#F2F0E8')
TEXT        = colors.HexColor('#1E2B1A')
TEXT_SOFT   = colors.HexColor('#4A5E44')
TEXT_MUTED  = colors.HexColor('#7A8C74')
WHITE       = colors.white
BORDER      = colors.HexColor('#D4CCBA')
LIGHT       = colors.HexColor('#F8F5EE')

# ── Tabelas CLT 2024 ───────────────────────────────────────
INSS_2024 = [
    (1412.00, 0.075),
    (2666.68, 0.09),
    (4000.03, 0.12),
    (7786.02, 0.14),
]
IRRF_2024 = [
    (2259.20,      0.0,    0.00),
    (2826.65,      0.075, 169.44),
    (3751.05,      0.15,  381.44),
    (4664.68,      0.225, 662.77),
    (float('inf'), 0.275, 896.00),
]

SALARIO_MIN_HORA   = 7.37
TOLERANCIA_MINUTOS = 10
PERC_BENEFICIO     = 0.02


def calcular_inss(salario: float) -> float:
    inss, anterior = 0.0, 0.0
    for teto, aliq in INSS_2024:
        if salario <= 0: break
        base = min(salario, teto) - anterior
        if base <= 0: break
        inss += base * aliq
        anterior = teto
        if salario <= teto: break
    return round(inss, 2)


def calcular_irrf(base: float) -> float:
    for teto, aliq, ded in IRRF_2024:
        if base <= teto:
            return max(0.0, round(base * aliq - ded, 2))
    return 0.0


def _horas(hora_str) -> float | None:
    if not hora_str: return None
    try:
        p = str(hora_str).strip().split(':')
        return int(p[0]) + int(p[1])/60 + (int(p[2]) if len(p) > 2 else 0)/3600
    except Exception:
        return None


def calcular_horas_trabalhadas(registros: list, turno: dict,
                                justificativas_aceitas: set = None) -> dict:
    from collections import defaultdict
    if justificativas_aceitas is None:
        justificativas_aceitas = set()

    tol = TOLERANCIA_MINUTOS / 60
    carga_diaria = 8.0
    turno_ent = turno_sai = None

    if turno and turno.get('entrada') and turno.get('saida'):
        te = _horas(turno['entrada'])
        ts = _horas(turno['saida'])
        if te is not None and ts is not None:
            delta = ts - te
            if delta < 0: delta += 24
            if turno.get('saida_almoco') and turno.get('retorno_almoco'):
                tsa = _horas(turno['saida_almoco'])
                tra = _horas(turno['retorno_almoco'])
                if tsa and tra:
                    alm = tra - tsa
                    if alm < 0: alm += 24
                    delta -= alm
            carga_diaria = delta
            turno_ent, turno_sai = te, ts

    pontos_dia = defaultdict(dict)
    for r in registros:
        pontos_dia[str(r['data'])][r['tipo']] = str(r['hora'])

    horas_normais = horas_extra50 = horas_extra100 = adicional_noturno = 0.0
    faltas_injust = 0
    dias_trabalhados = 0
    semanas = defaultdict(lambda: {'trabalhou': [], 'falta_injusta_sexta': False})

    for data_str, pontos in pontos_dia.items():
        try:
            d = datetime.strptime(data_str, '%Y-%m-%d').date()
        except Exception:
            continue

        ent_h = _horas(pontos.get('entrada'))
        sai_h = _horas(pontos.get('saida'))
        semana_key = (d.isocalendar()[0], d.isocalendar()[1])

        if not ent_h or not sai_h:
            if data_str in justificativas_aceitas:
                horas_normais += carga_diaria
                dias_trabalhados += 1
                semanas[semana_key]['trabalhou'].append(d.weekday())
            else:
                faltas_injust += 1
                if d.weekday() == 4:
                    semanas[semana_key]['falta_injusta_sexta'] = True
            continue

        # Tolerância entrada
        if turno_ent is not None:
            atraso = ent_h - turno_ent
            if atraso < 0: atraso += 24
            if 0 < atraso <= tol:
                ent_h = turno_ent

        # Tolerância saída
        if turno_sai is not None:
            antecip = turno_sai - sai_h
            if antecip < 0: antecip += 24
            if 0 < antecip <= tol:
                sai_h = turno_sai

        delta = sai_h - ent_h
        if delta < 0: delta += 24

        sa_h = _horas(pontos.get('saida_almoco'))
        ra_h = _horas(pontos.get('retorno_almoco'))
        if sa_h and ra_h:
            alm = ra_h - sa_h
            if alm < 0: alm += 24
            delta -= alm

        dias_trabalhados += 1
        semanas[semana_key]['trabalhou'].append(d.weekday())

        if turno and turno.get('adicional_not'):
            adicional_noturno += delta

        extra = delta - carga_diaria
        if extra > tol:
            horas_normais += carga_diaria
            if d.weekday() == 6:
                horas_extra100 += extra
            else:
                horas_extra50 += extra
        else:
            horas_normais += delta

    total_dsr = sum(1 for info in semanas.values()
                    if info['trabalhou'] and not info['falta_injusta_sexta'])

    return {
        'horas_normais':     round(horas_normais, 2),
        'horas_extra50':     round(horas_extra50, 2),
        'horas_extra100':    round(horas_extra100, 2),
        'faltas':            faltas_injust,
        'adicional_noturno': round(adicional_noturno, 2),
        'dias_trabalhados':  dias_trabalhados,
        'total_dsr':         total_dsr,
        'carga_diaria':      round(carga_diaria, 2),
    }


def calcular_holerite(funcionario: dict, registros: list,
                      turno: dict, beneficios: list,
                      mes: int, ano: int,
                      justificativas_aceitas: set = None) -> dict:

    salario_base  = float(funcionario.get('salario_base', 0))
    tipo_contrato = funcionario.get('tipo_contrato', 'clt')
    eh_estagiario = tipo_contrato in ('estagiario', 'aprendiz')
    horas_mes     = 220.0
    valor_hora    = salario_base / horas_mes if horas_mes else 0

    horas = calcular_horas_trabalhadas(registros, turno, justificativas_aceitas)

    proventos = []

    # 101 — Salário Base
    proventos.append({'codigo': '101', 'descricao': 'Salário Base',
                      'ref': f'{horas_mes:.0f}h', 'valor': salario_base})

    # 102/103 — Horas extras (CLT apenas)
    if not eh_estagiario:
        if horas['horas_extra50'] > 0:
            val = round(valor_hora * horas['horas_extra50'] * 1.5, 2)
            proventos.append({'codigo': '102', 'descricao': 'Horas Extras 50%',
                              'ref': f"{horas['horas_extra50']:.2f}h", 'valor': val})
        if horas['horas_extra100'] > 0:
            val = round(valor_hora * horas['horas_extra100'] * 2.0, 2)
            proventos.append({'codigo': '103', 'descricao': 'Horas Extras 100%',
                              'ref': f"{horas['horas_extra100']:.2f}h", 'valor': val})

    # 104 — Adicional Noturno
    if horas['adicional_noturno'] > 0:
        val = round(valor_hora * horas['adicional_noturno'] * 0.20, 2)
        proventos.append({'codigo': '104', 'descricao': 'Adicional Noturno 20%',
                          'ref': f"{horas['adicional_noturno']:.2f}h", 'valor': val})

    # 105 — DSR
    valor_dsr = round((salario_base / 30) * horas['total_dsr'], 2)
    if valor_dsr > 0:
        proventos.append({'codigo': '105',
                          'descricao': f"DSR ({horas['total_dsr']} semana(s))",
                          'ref': str(horas['total_dsr']), 'valor': valor_dsr})

    # 106 — 13º proporcional
    decimo = round(salario_base / 12, 2)
    proventos.append({'codigo': '106', 'descricao': '13º Salário (1/12)',
                      'ref': '1/12', 'valor': decimo})

    # 2XX — Benefícios
    for b in beneficios:
        proventos.append({'codigo': f"2{b['id']:02d}", 'descricao': b['nome'],
                          'ref': '—', 'valor': float(b['valor'])})

    total_proventos = sum(p['valor'] for p in proventos)

    # Base tributável
    sal_calc = salario_base + valor_dsr + decimo
    for p in proventos:
        if p['codigo'] in ('102', '103', '104'):
            sal_calc += p['valor']

    descontos = []

    # Faltas injustificadas
    if horas['faltas'] > 0:
        val_falta = round(valor_hora * horas['carga_diaria'] * horas['faltas'], 2)
        descontos.append({'codigo': '001',
                          'descricao': f"Faltas ({horas['faltas']} dia(s))",
                          'ref': str(horas['faltas']), 'valor': val_falta})
        sal_calc -= val_falta

    # INSS
    inss = calcular_inss(sal_calc)
    # Determina alíquota efetiva para exibição
    aliq_inss = '—'
    for teto, aliq in INSS_2024:
        if sal_calc <= teto:
            aliq_inss = f'{int(aliq*100)}%'
            break
    descontos.append({'codigo': '501', 'descricao': 'INSS',
                      'ref': aliq_inss, 'valor': inss})

    # IRRF
    base_irrf = max(0, sal_calc - inss)
    irrf = calcular_irrf(base_irrf)
    if irrf > 0:
        aliq_irrf = '—'
        for teto, aliq, _ in IRRF_2024:
            if base_irrf <= teto:
                aliq_irrf = f'{int(aliq*100)}%' if aliq > 0 else 'Isento'
                break
        descontos.append({'codigo': '502', 'descricao': 'IRRF',
                          'ref': aliq_irrf, 'valor': irrf})

    # 9XX — Desconto benefícios (2% do salário base)
    for b in beneficios:
        val_desc = round(min(salario_base * PERC_BENEFICIO, float(b['valor'])), 2)
        descontos.append({'codigo': f"9{b['id']:02d}",
                          'descricao': f"Desc. {b['nome']} (2%)",
                          'ref': '2%', 'valor': val_desc})

    total_descontos = sum(d['valor'] for d in descontos)
    salario_liquido = round(total_proventos - total_descontos, 2)

    return {
        'mes': mes, 'ano': ano,
        'proventos':       proventos,
        'descontos':       descontos,
        'total_proventos': round(total_proventos, 2),
        'total_descontos': round(total_descontos, 2),
        'salario_bruto':   round(sal_calc, 2),
        'salario_liquido': salario_liquido,
        'inss':            inss,
        'irrf':            irrf,
        'fgts':            round(sal_calc * 0.08, 2),
        'base_irrf':       round(base_irrf, 2),
        'horas':           horas,
        'decimo':          decimo,
        'dsr':             valor_dsr,
        'tipo_contrato':   tipo_contrato,
    }


def gerar_pdf_holerite(dados: dict, funcionario: dict, empresa: dict) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4,
                            leftMargin=1.8*cm, rightMargin=1.8*cm,
                            topMargin=1.8*cm, bottomMargin=1.8*cm)
    story = []

    def ps(name, **kw):
        base = getSampleStyleSheet()['Normal']
        return ParagraphStyle(name, parent=base, **kw)

    def brl(v):
        v = float(v or 0)
        s = f'{abs(v):,.2f}'.replace(',','X').replace('.', ',').replace('X','.')
        return f'R$ {s}'

    MESES = ['','Janeiro','Fevereiro','Março','Abril','Maio','Junho',
             'Julho','Agosto','Setembro','Outubro','Novembro','Dezembro']

    tipo_label = {'clt': 'CLT', 'estagiario': 'Estágio', 'aprendiz': 'Aprendiz'}

    # ── 1. CABEÇALHO EMPRESA ─────────────────────────────
    empresa_nome = empresa.get('nome', 'Empresa')
    empresa_cnpj = empresa.get('cnpj', '')
    empresa_end  = empresa.get('endereco', '')
    competencia  = f"{MESES[dados['mes']]} / {dados['ano']}"

    cab = Table([[
        Paragraph(empresa_nome,
                  ps('en', fontSize=16, fontName='Helvetica-Bold',
                     textColor=WHITE)),
        Paragraph(f'CNPJ: {empresa_cnpj}<br/>{empresa_end}',
                  ps('ed', fontSize=8.5, textColor=VERDE_PALE, alignment=TA_RIGHT)),
    ]], colWidths=['55%', '45%'])
    cab.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), VERDE_ESC),
        ('TOPPADDING',    (0,0), (-1,-1), 14),
        ('BOTTOMPADDING', (0,0), (-1,-1), 14),
        ('LEFTPADDING',   (0,0), (0,-1), 16),
        ('RIGHTPADDING',  (-1,0), (-1,-1), 16),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ]))
    story.append(cab)

    # Faixa verde com competência
    comp = Table([[
        Paragraph('RECIBO DE PAGAMENTO',
                  ps('rp', fontSize=10, fontName='Helvetica-Bold',
                     textColor=VERDE_ESC, alignment=TA_LEFT)),
        Paragraph(competencia,
                  ps('cp', fontSize=10, fontName='Helvetica-Bold',
                     textColor=VERDE_ESC, alignment=TA_RIGHT)),
    ]], colWidths=['50%', '50%'])
    comp.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), VERDE_PALE),
        ('TOPPADDING',    (0,0), (-1,-1), 7),
        ('BOTTOMPADDING', (0,0), (-1,-1), 7),
        ('LEFTPADDING',   (0,0), (-1,-1), 16),
        ('RIGHTPADDING',  (0,0), (-1,-1), 16),
    ]))
    story.append(comp)

    # ── 2. DADOS DO FUNCIONÁRIO ───────────────────────────
    nome_func  = funcionario.get('nome', '—')
    cpf_func   = funcionario.get('cpf', '—')
    cargo_func = funcionario.get('cargo', '—')
    dep_func   = funcionario.get('departamento_nome', '—')
    adm_func   = str(funcionario.get('data_admissao', '—'))
    tc_func    = tipo_label.get(dados.get('tipo_contrato', 'clt'), 'CLT')
    turno_func = funcionario.get('turno_nome', '—')

    def campo(label, valor):
        return [
            Paragraph(label, ps(f'fl{label}', fontSize=8,
                                textColor=TEXT_SOFT, fontName='Helvetica-Bold')),
            Paragraph(valor, ps(f'fv{label}', fontSize=10, textColor=TEXT)),
        ]

    func_data = [
        [*campo('Funcionário', nome_func), *campo('CPF', cpf_func),     *campo('Admissão', adm_func)],
        [*campo('Cargo',       cargo_func), *campo('Departamento', dep_func), *campo('Vínculo / Turno', f'{tc_func}  ·  {turno_func}')],
    ]
    func_tbl = Table(func_data, colWidths=['16%','17%','16%','17%','16%','18%'])
    func_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), VERDE_BG),
        ('TOPPADDING',    (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('LEFTPADDING',   (0,0), (-1,-1), 10),
        ('RIGHTPADDING',  (0,0), (-1,-1), 10),
        ('LINEBELOW', (0,0), (-1,0), 0.3, VERDE_PALE),
        ('LINEBELOW', (0,1), (-1,1), 0.5, VERDE_MED),
    ]))
    story.append(func_tbl)

    # ── 3. TABELA DE EVENTOS ──────────────────────────────
    s_th  = ps('th',  fontSize=8,  fontName='Helvetica-Bold',
                      textColor=VERDE_PALE, alignment=TA_CENTER)
    s_th_l= ps('thl', fontSize=8,  fontName='Helvetica-Bold', textColor=VERDE_PALE)
    s_cod = ps('cod', fontSize=8.5, textColor=TEXT_MUTED, alignment=TA_CENTER)
    s_desc= ps('dsc', fontSize=9,   textColor=TEXT)
    s_ref = ps('ref', fontSize=8.5, textColor=TEXT_MUTED, alignment=TA_CENTER)
    s_prov= ps('prv', fontSize=9,   textColor=TEXT, alignment=TA_RIGHT)
    s_desc_val = ps('dvl', fontSize=9, textColor=VINHO, alignment=TA_RIGHT)
    s_tot = ps('tot', fontSize=9.5, fontName='Helvetica-Bold',
                      textColor=TEXT, alignment=TA_RIGHT)
    s_tot_d = ps('totd', fontSize=9.5, fontName='Helvetica-Bold',
                         textColor=VINHO, alignment=TA_RIGHT)
    s_tot_l = ps('totl', fontSize=9,   fontName='Helvetica-Bold', textColor=TEXT_SOFT)

    header = [
        Paragraph('CÓD.', s_th),
        Paragraph('DESCRIÇÃO', s_th_l),
        Paragraph('REF.', s_th),
        Paragraph('PROVENTOS', s_th),
        Paragraph('DESCONTOS', s_th),
    ]
    ev_rows = [header]

    # Junta proventos e descontos em linhas separadas
    all_events = (
        [(p['codigo'], p['descricao'], p['ref'], brl(p['valor']), '')
         for p in dados['proventos']] +
        [(d['codigo'], d['descricao'], d['ref'], '', brl(d['valor']))
         for d in dados['descontos']]
    )

    for i, (cod, desc, ref, prov, desc_val) in enumerate(all_events):
        bg = WHITE if i % 2 == 0 else LIGHT
        ev_rows.append([
            Paragraph(cod, s_cod),
            Paragraph(desc, s_desc),
            Paragraph(str(ref), s_ref),
            Paragraph(prov, s_prov),
            Paragraph(desc_val, s_desc_val),
        ])

    # Linha de totais
    ev_rows.append([
        Paragraph('', s_cod),
        Paragraph('', s_desc),
        Paragraph('TOTAIS', s_tot_l),
        Paragraph(brl(dados['total_proventos']), s_tot),
        Paragraph(brl(dados['total_descontos']), s_tot_d),
    ])

    n = len(ev_rows)
    ev_tbl = Table(ev_rows, colWidths=['9%', '43%', '12%', '18%', '18%'])
    ev_style = [
        ('BACKGROUND', (0,0), (-1,0), VERDE_ESC),
        ('BACKGROUND', (0,-1), (-1,-1), VERDE_BG),
        ('TOPPADDING',    (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
        ('LEFTPADDING',   (0,0), (-1,-1), 8),
        ('RIGHTPADDING',  (0,0), (-1,-1), 8),
        ('LINEBELOW', (0,-1), (-1,-1), 0.5, VERDE_MED),
        ('LINEABOVE', (0,-1), (-1,-1), 0.5, VERDE_MED),
    ]
    # Fundo alternado
    for i in range(1, n-1):
        bg = WHITE if (i % 2 == 1) else LIGHT
        ev_style.append(('BACKGROUND', (0,i), (-1,i), bg))
        ev_style.append(('LINEBELOW', (0,i), (-1,i), 0.3, BORDER))

    ev_tbl.setStyle(TableStyle(ev_style))
    story.append(ev_tbl)

    # ── 4. BARRA DO LÍQUIDO ───────────────────────────────
    liq_tbl = Table([[
        Paragraph('SALÁRIO LÍQUIDO A RECEBER',
                  ps('llt', fontSize=11, fontName='Helvetica-Bold',
                     textColor=VERDE_PALE)),
        Paragraph(brl(dados['salario_liquido']),
                  ps('llv', fontSize=18, fontName='Helvetica-Bold',
                     textColor=WHITE, alignment=TA_RIGHT)),
    ]], colWidths=['55%', '45%'])
    liq_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), VERDE),
        ('TOPPADDING',    (0,0), (-1,-1), 12),
        ('BOTTOMPADDING', (0,0), (-1,-1), 12),
        ('LEFTPADDING',   (0,0), (-1,-1), 16),
        ('RIGHTPADDING',  (0,0), (-1,-1), 16),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ]))
    story.append(liq_tbl)

    # ── 5. BASES DE CÁLCULO ───────────────────────────────
    s_bl = ps('bl', fontSize=7.5, fontName='Helvetica-Bold',
                    textColor=TEXT_SOFT)
    s_bv = ps('bv', fontSize=9.5, fontName='Helvetica-Bold', textColor=TEXT)

    bases = Table([[
        Paragraph('BASE INSS',   s_bl),
        Paragraph('BASE IRRF',   s_bl),
        Paragraph('FGTS (8%)',   s_bl),
        Paragraph('13º PROPORCIONAL', s_bl),
        Paragraph('DIAS TRABALHADOS', s_bl),
    ],[
        Paragraph(brl(dados['salario_bruto']), s_bv),
        Paragraph(brl(dados['base_irrf']),     s_bv),
        Paragraph(brl(dados['fgts']),          s_bv),
        Paragraph(brl(dados['decimo']),        s_bv),
        Paragraph(str(dados['horas']['dias_trabalhados']), s_bv),
    ]], colWidths=['20%','20%','20%','20%','20%'])
    bases.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), VERDE_BG),
        ('TOPPADDING',    (0,0), (-1,0), 8),
        ('TOPPADDING',    (0,1), (-1,1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('LEFTPADDING',   (0,0), (-1,-1), 10),
        ('LINEBELOW', (0,-1), (-1,-1), 0.5, VERDE_PALE),
        ('LINEABOVE', (0,0),  (-1,0),  0.5, VERDE_MED),
    ]))
    story.append(bases)

    # ── 6. INFORMATIVO DSR E FALTAS ───────────────────────
    horas = dados['horas']
    info_items = []
    if horas['horas_extra50'] > 0 or horas['horas_extra100'] > 0:
        info_items.append(
            f"H. Extras 50%: {horas['horas_extra50']:.2f}h    "
            f"H. Extras 100%: {horas['horas_extra100']:.2f}h"
        )
    if horas['faltas'] > 0:
        info_items.append(f"Faltas injustificadas: {horas['faltas']} dia(s)")
    if horas['adicional_noturno'] > 0:
        info_items.append(f"Adicional noturno: {horas['adicional_noturno']:.2f}h")
    info_items.append(f"DSR: {horas['total_dsr']} semana(s) com direito")

    if dados.get('tipo_contrato') in ('estagiario', 'aprendiz'):
        info_items.append('Vínculo: Estágio/Aprendiz — horas extras não aplicáveis')

    if info_items:
        info_str = '    ·    '.join(info_items)
        info_row = Table([[
            Paragraph(info_str,
                      ps('inf', fontSize=7.5, textColor=TEXT_MUTED))
        ]], colWidths=['100%'])
        info_row.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,-1), LIGHT),
            ('TOPPADDING',    (0,0), (-1,-1), 6),
            ('BOTTOMPADDING', (0,0), (-1,-1), 6),
            ('LEFTPADDING',   (0,0), (-1,-1), 16),
            ('LINEBELOW', (0,0), (-1,0), 0.3, BORDER),
        ]))
        story.append(info_row)

    # ── 7. ASSINATURAS ────────────────────────────────────
    story.append(Spacer(1, 0.7*cm))

    assin = Table([[
        Table([[
            Paragraph('', ps('al', fontSize=9)),
            HRFlowable(width='100%', thickness=0.5, color=BORDER),
            Paragraph('Assinatura do Funcionário',
                      ps('af', fontSize=8, textColor=TEXT_MUTED, alignment=TA_CENTER)),
        ]], colWidths=['100%']),
        Table([[
            Paragraph('', ps('ar', fontSize=9)),
            HRFlowable(width='100%', thickness=0.5, color=BORDER),
            Paragraph('Assinatura do Empregador',
                      ps('ae', fontSize=8, textColor=TEXT_MUTED, alignment=TA_CENTER)),
        ]], colWidths=['100%']),
    ]], colWidths=['48%', '48%'], colGaps=None)
    assin.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'BOTTOM'),
        ('LEFTPADDING',  (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
        ('TOPPADDING',   (0,0), (-1,-1), 0),
        ('BOTTOMPADDING',(0,0), (-1,-1), 0),
        ('COLPADDING',   (0,0), (-1,-1), 10),
    ]))
    story.append(assin)

    # ── 8. RODAPÉ ─────────────────────────────────────────
    story.append(Spacer(1, 0.4*cm))
    rodape = Table([[
        Paragraph(
            f'RH Control  ·  Gerado em {datetime.now().strftime("%d/%m/%Y %H:%M")}  ·  '
            f'Documento informativo — não substitui original assinado',
            ps('rod', fontSize=7, textColor=TEXT_MUTED, alignment=TA_CENTER))
    ]], colWidths=['100%'])
    rodape.setStyle(TableStyle([
        ('TOPPADDING',    (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LINEABOVE', (0,0), (-1,0), 0.3, BORDER),
    ]))
    story.append(rodape)

    doc.build(story)
    return buf.getvalue()


def salvar_holerite(pdf_bytes: bytes, funcionario_id: int,
                    mes: int, ano: int,
                    output_dir: str = 'static/holerites') -> str:
    os.makedirs(output_dir, exist_ok=True)
    filename = f'holerite_{funcionario_id}_{mes:02d}_{ano}.pdf'
    path = os.path.join(output_dir, filename)
    with open(path, 'wb') as f:
        f.write(pdf_bytes)
    return path
