"""
SmartPonto — utils/gerar_planilha.py
Gera planilha XLSX de registros de ponto com openpyxl.

Funções exportadas:
  gerar_xlsx_ponto(registros, funcionario, empresa, mes, ano) -> bytes
  gerar_xlsx_todos(lista_funcionarios, empresa, mes, ano)     -> bytes  (aba por func)
  salvar_planilha(xlsx_bytes, funcionario_id, mes, ano, output_dir) -> str
"""

import io
import os
import calendar
from datetime import datetime, date, timedelta
from collections import defaultdict

import openpyxl
from openpyxl.styles import (
    Font, Fill, PatternFill, Alignment, Border, Side, GradientFill
)
from openpyxl.utils import get_column_letter

# ── Paleta SmartPonto ──────────────────────────────────────
C_CAFE  = 'FF4C3D19'
C_KOMBU = 'FF354024'
C_MOSS  = 'FF889063'
C_TAN   = 'FFCFBB99'
C_BONE  = 'FFE5D7C4'
C_WHITE = 'FFFFFFFF'
C_LIGHT = 'FFF5F1EB'
C_ERR   = 'FFFDECEA'
C_WARN  = 'FFFFF8E1'
C_OK    = 'FFE6F4EA'

DIAS_PT = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo']
MESES_PT = ['', 'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
            'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro']


def _fill(hex_color: str) -> PatternFill:
    return PatternFill('solid', fgColor=hex_color)


def _font(bold=False, color=C_CAFE, size=10) -> Font:
    return Font(name='Calibri', bold=bold, color=color, size=size)


def _border_thin() -> Border:
    s = Side(style='thin', color='FFD6CDB8')
    return Border(left=s, right=s, top=s, bottom=s)


def _align(h='left', v='center', wrap=False) -> Alignment:
    return Alignment(horizontal=h, vertical=v, wrap_text=wrap)


def _status_registro(dia_data: date, pontos: dict, turno: dict) -> tuple:
    """Retorna (total_horas_str, horas_extras_str, status_str, cor_bg)."""
    ent = pontos.get('entrada')
    sai = pontos.get('saida')

    if not ent or not sai:
        if dia_data.weekday() >= 5:  # fim de semana
            return ('—', '—', 'Folga', C_BONE)
        return ('—', '—', 'Falta', C_ERR[2:])  # remove 'FF' p/ comparação abaixo

    fmt = '%H:%M:%S'
    t_ent = datetime.strptime(ent, fmt)
    t_sai = datetime.strptime(sai, fmt)
    delta = (t_sai - t_ent).total_seconds() / 3600
    if delta < 0:
        delta += 24

    sa = pontos.get('saida_almoco')
    ra = pontos.get('retorno_almoco')
    if sa and ra:
        t_sa = datetime.strptime(sa, fmt)
        t_ra = datetime.strptime(ra, fmt)
        alm = (t_ra - t_sa).total_seconds() / 3600
        if alm < 0: alm += 24
        delta -= alm

    # carga diária esperada
    carga = 8.0
    if turno:
        try:
            te = datetime.strptime(turno['entrada'], fmt)
            ts = datetime.strptime(turno['saida'],   fmt)
            cd = (ts - te).total_seconds() / 3600
            if cd < 0: cd += 24
            if turno.get('saida_almoco') and turno.get('retorno_almoco'):
                tsa = datetime.strptime(turno['saida_almoco'],   fmt)
                tra = datetime.strptime(turno['retorno_almoco'], fmt)
                alm_t = (tra - tsa).total_seconds() / 3600
                if alm_t < 0: alm_t += 24
                cd -= alm_t
            carga = cd
        except Exception:
            pass

    extra = delta - carga
    h_total = f"{int(delta)}h{int((delta % 1)*60):02d}"
    h_extra = f"{int(extra)}h{int((abs(extra) % 1)*60):02d}" if abs(extra) >= 0.01 else '—'

    if extra > 0:
        status = 'H. Extra'
        cor = C_WARN[2:]
    elif extra < -0.08:  # tolerância 5 min
        status = 'Incompleto'
        cor = C_ERR[2:]
    else:
        status = 'Normal'
        cor = C_OK[2:]

    return (h_total, h_extra, status, cor)


def _preencher_aba(ws, registros: list, funcionario: dict,
                   empresa: dict, mes: int, ano: int):
    """Preenche uma aba (worksheet) com os dados do funcionário."""

    # ── Cabeçalho empresa ─────────────────────────────────
    ws.merge_cells('A1:K1')
    ws['A1'] = empresa.get('nome', 'Empresa')
    ws['A1'].font      = _font(bold=True, color=C_WHITE, size=14)
    ws['A1'].fill      = _fill(C_KOMBU)
    ws['A1'].alignment = _align('center')
    ws.row_dimensions[1].height = 30

    ws.merge_cells('A2:K2')
    ws['A2'] = f"CNPJ: {empresa.get('cnpj','—')}   |   {empresa.get('endereco','')}"
    ws['A2'].font      = _font(color=C_TAN, size=9)
    ws['A2'].fill      = _fill(C_KOMBU)
    ws['A2'].alignment = _align('center')

    # ── Dados do funcionário ──────────────────────────────
    ws.merge_cells('A3:K3')
    ws['A3'] = (
        f"Funcionário: {funcionario.get('nome','—')}   |   "
        f"CPF: {funcionario.get('cpf','—')}   |   "
        f"Cargo: {funcionario.get('cargo','—')}   |   "
        f"Competência: {MESES_PT[mes]}/{ano}"
    )
    ws['A3'].font      = _font(bold=True, color=C_CAFE, size=10)
    ws['A3'].fill      = _fill(C_BONE)
    ws['A3'].alignment = _align('center')
    ws.row_dimensions[3].height = 20

    # Linha vazia
    ws.row_dimensions[4].height = 6

    # ── Cabeçalho da tabela ───────────────────────────────
    cols = ['Data', 'Dia', 'Turno', 'Entrada', 'S.Almoço',
            'Retorno', 'Saída', 'Total Horas', 'H. Extras', 'Status', 'Obs']
    for col_idx, titulo in enumerate(cols, start=1):
        cell = ws.cell(row=5, column=col_idx, value=titulo)
        cell.font      = _font(bold=True, color=C_WHITE, size=9)
        cell.fill      = _fill(C_KOMBU)
        cell.alignment = _align('center')
        cell.border    = _border_thin()
    ws.row_dimensions[5].height = 18

    # ── Organizar registros por data ──────────────────────
    turno = funcionario.get('turno') or {}
    turno_nome = turno.get('nome', '—') if turno else '—'

    pontos_dia = defaultdict(dict)
    for r in registros:
        pontos_dia[r['data']][r['tipo']] = r['hora']

    # Gera todas as datas do mês
    _, dias_no_mes = calendar.monthrange(ano, mes)
    totais = {'dias': 0, 'horas': 0.0, 'extras': 0.0, 'faltas': 0}

    for dia in range(1, dias_no_mes + 1):
        data_ref = date(ano, mes, dia)
        data_str = data_ref.strftime('%Y-%m-%d')
        pontos   = pontos_dia.get(data_str, {})
        row_idx  = 5 + dia

        h_total, h_extra, status, cor = _status_registro(data_ref, pontos, turno)

        valores = [
            data_ref.strftime('%d/%m/%Y'),
            DIAS_PT[data_ref.weekday()],
            turno_nome,
            _fmt_hora(pontos.get('entrada')),
            _fmt_hora(pontos.get('saida_almoco')),
            _fmt_hora(pontos.get('retorno_almoco')),
            _fmt_hora(pontos.get('saida')),
            h_total,
            h_extra,
            status,
            '',  # obs
        ]

        bg = C_BONE if data_ref.weekday() >= 5 else ('FF' + cor if len(cor) == 6 else cor)
        if data_ref.weekday() >= 5:
            bg = C_BONE

        for col_idx, val in enumerate(valores, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.font      = _font(size=9)
            cell.fill      = _fill(bg)
            cell.alignment = _align('center')
            cell.border    = _border_thin()

        ws.row_dimensions[row_idx].height = 16

        # acumula totais
        if status not in ('Falta', 'Folga', '—') and h_total != '—':
            totais['dias'] += 1
            try:
                partes = h_total.replace('h', ':').split(':')
                totais['horas'] += int(partes[0]) + int(partes[1]) / 60
            except Exception:
                pass
        if status == 'Falta':
            totais['faltas'] += 1
        if h_extra not in ('—', '') and status == 'H. Extra':
            try:
                partes = h_extra.replace('h', ':').split(':')
                totais['extras'] += int(partes[0]) + int(partes[1]) / 60
            except Exception:
                pass

    # ── Linha de totais ───────────────────────────────────
    tot_row = 5 + dias_no_mes + 1
    ws.merge_cells(f'A{tot_row}:G{tot_row}')
    ws[f'A{tot_row}'] = 'TOTAIS DO MÊS'
    ws[f'A{tot_row}'].font      = _font(bold=True, color=C_WHITE, size=10)
    ws[f'A{tot_row}'].fill      = _fill(C_CAFE)
    ws[f'A{tot_row}'].alignment = _align('center')

    tot_vals = [
        f"{totais['dias']} dias",
        _horas_fmt(totais['horas']),
        _horas_fmt(totais['extras']),
        f"{totais['faltas']} falta(s)",
        '',
    ]
    for i, val in enumerate(tot_vals, start=7):
        cell = ws.cell(row=tot_row, column=i, value=val)
        cell.font      = _font(bold=True, color=C_WHITE, size=9)
        cell.fill      = _fill(C_CAFE)
        cell.alignment = _align('center')
        cell.border    = _border_thin()
    ws.row_dimensions[tot_row].height = 20

    # ── Larguras das colunas ──────────────────────────────
    larguras = [12, 10, 18, 9, 10, 9, 9, 12, 10, 12, 20]
    for i, w in enumerate(larguras, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # Congela cabeçalho
    ws.freeze_panes = 'A6'


def _fmt_hora(hora_str):
    """Formata HH:MM:SS → HH:MM ou retorna '—'."""
    if not hora_str:
        return '—'
    return str(hora_str)[:5]


def _horas_fmt(horas_float: float) -> str:
    h = int(horas_float)
    m = int((horas_float - h) * 60)
    return f"{h}h{m:02d}"


# ── API pública ────────────────────────────────────────────

def gerar_xlsx_ponto(registros: list, funcionario: dict,
                     empresa: dict, mes: int, ano: int) -> bytes:
    """Gera XLSX de um único funcionário e retorna bytes."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = funcionario.get('nome', 'Funcionário')[:31]

    _preencher_aba(ws, registros, funcionario, empresa, mes, ano)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def gerar_xlsx_todos(lista_funcionarios: list, empresa: dict,
                     mes: int, ano: int) -> bytes:
    """
    Gera XLSX com uma aba por funcionário.
    lista_funcionarios: lista de dicts com chaves 'funcionario', 'registros'
    """
    wb = openpyxl.Workbook()
    wb.remove(wb.active)  # remove aba padrão

    for item in lista_funcionarios:
        func = item['funcionario']
        regs = item['registros']
        nome_aba = func.get('nome', 'Func')[:31]
        # remove chars inválidos para nome de aba
        for ch in r'\/*?:[]\x00':
            nome_aba = nome_aba.replace(ch, '_')
        ws = wb.create_sheet(title=nome_aba)
        _preencher_aba(ws, regs, func, empresa, mes, ano)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def salvar_planilha(xlsx_bytes: bytes, funcionario_id,
                    mes: int, ano: int,
                    output_dir: str = 'static/planilhas') -> str:
    """Salva o XLSX em disco e retorna o path relativo."""
    os.makedirs(output_dir, exist_ok=True)
    suffix = str(funcionario_id) if funcionario_id else 'todos'
    filename = f"ponto_{suffix}_{mes:02d}_{ano}.xlsx"
    path = os.path.join(output_dir, filename)
    with open(path, 'wb') as f:
        f.write(xlsx_bytes)
    return path
