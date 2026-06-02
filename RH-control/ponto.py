"""
RH Control — ponto.py
Totem desktop: tkinter + OpenCV + face_recognition
Build exe: pyinstaller --onefile --windowed --icon=pics/logo.ico --name=RHControl ponto.py
"""

import tkinter as tk
import threading, time, os, sys
from datetime import datetime
from pathlib import Path

import cv2
import face_recognition
import numpy as np
import requests
from PIL import Image, ImageTk

# ── Config ─────────────────────────────────────────────────
API_BASE   = 'http://127.0.0.1:8080/api'
TOLERANCE  = 0.52
CAM_INDEX  = 0

# ── Paths ──────────────────────────────────────────────────
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).parent

FOTOS_DIR = BASE_DIR / 'static' / 'fotos'
PICS_DIR  = BASE_DIR / 'pics'
LOGO_PATH = PICS_DIR / 'logo.png'

# ── Paleta ─────────────────────────────────────────────────
COFFEE  = '#371E13'
MAROON  = '#5E2A25'
CLAY    = '#C0AA8A'
CREME   = '#E1D3A9'
LEATHER = '#734F31'
PEACH   = '#A85530'
BG      = '#F5EFE4'
WHITE   = '#FFFFFF'

# ── Encodings ──────────────────────────────────────────────
def carregar_encodings() -> dict:
    """Lê fotos em static/fotos/{id}_{n}.jpg e retorna {fid: [enc, ...]}"""
    enc = {}
    if not FOTOS_DIR.exists():
        return enc
    for p in list(FOTOS_DIR.glob('*.jpg')) + list(FOTOS_DIR.glob('*.png')):
        partes = p.stem.split('_')
        if not partes[0].isdigit():
            continue
        fid = int(partes[0])
        try:
            img  = face_recognition.load_image_file(str(p))
            encs = face_recognition.face_encodings(img)
            if encs:
                enc.setdefault(fid, []).append(encs[0])
        except Exception:
            pass
    return enc

# ── API ────────────────────────────────────────────────────
def registrar_api(fid: int) -> dict:
    resp = requests.post(f'{API_BASE}/ponto/registrar-totem',
                         json={'funcionario_id': fid}, timeout=5)
    resp.raise_for_status()
    return resp.json()

def buscar_turnos() -> list:
    try:
        resp = requests.get(f'{API_BASE}/rh/turnos', timeout=3)
        return resp.json().get('turnos', [])
    except Exception:
        return []

# ── Popup ──────────────────────────────────────────────────
def popup(master, titulo: str, msg: str, cor: str = LEATHER, dur: int = 4):
    win = tk.Toplevel(master)
    win.overrideredirect(True)
    win.attributes('-topmost', True)
    win.configure(bg=cor)
    w, h = 440, 130
    sx, sy = master.winfo_screenwidth(), master.winfo_screenheight()
    win.geometry(f'{w}x{h}+{(sx-w)//2}+{(sy-h)//2}')
    tk.Label(win, text=titulo, bg=cor, fg=CREME,
             font=('Inter', 13, 'bold')).pack(pady=(18,4))
    tk.Label(win, text=msg, bg=cor, fg=CLAY,
             font=('Inter', 11), wraplength=400).pack()
    win.after(dur*1000, win.destroy)

# ── Alertas turno ──────────────────────────────────────────
class AlertasTurno(threading.Thread):
    def __init__(self, master):
        super().__init__(daemon=True)
        self.master   = master
        self.turnos   = []
        self.alertados = set()

    def run(self):
        try:
            self.turnos = buscar_turnos()
        except Exception:
            pass
        while True:
            agora = datetime.now()
            for t in self.turnos:
                for campo in ('entrada','saida_almoco','retorno_almoco','saida'):
                    hs = t.get(campo)
                    if not hs: continue
                    try:
                        h, m, *_ = str(hs).split(':')
                        alvo = agora.replace(hour=int(h), minute=int(m), second=0, microsecond=0)
                        diff = (alvo - agora).total_seconds()
                        chave = (t['id'], campo, agora.date())
                        if 0 < diff <= 120 and chave not in self.alertados:
                            self.alertados.add(chave)
                            label = {'entrada':'Entrada','saida_almoco':'Saída Almoço',
                                     'retorno_almoco':'Retorno','saida':'Saída'}.get(campo, campo)
                            mins = int(diff//60)+1
                            self.master.after(0, lambda la=label, mi=mins: popup(
                                self.master, '⏰  Atenção',
                                f'{la} em aprox. {mi} minuto(s)!\nApresente-se ao totem.',
                                LEATHER))
                    except Exception:
                        pass
            time.sleep(30)

# ══════════════════════════════════════════════════════════
# App principal
# ══════════════════════════════════════════════════════════
class PontoApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('RH Control — Totem de Ponto')
        self.configure(bg=BG)
        self.resizable(False, False)

        # Ícone da janela
        if LOGO_PATH.exists():
            try:
                icon = ImageTk.PhotoImage(Image.open(str(LOGO_PATH)).resize((32,32)))
                self.iconphoto(True, icon)
                self._icon_ref = icon   # evita GC
            except Exception:
                pass

        w, h = 880, 570
        sx, sy = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f'{w}x{h}+{(sx-w)//2}+{(sy-h)//2}')

        self.encodings     = {}
        self.cap           = None
        self._frame_rgb    = None
        self._reconhecendo = False

        self._build_ui()
        self._carregar_encodings_async()
        self._iniciar_camera()
        AlertasTurno(self).start()
        self._tick()
        self.protocol('WM_DELETE_WINDOW', self._fechar)

    # ── UI ─────────────────────────────────────────────────
    def _build_ui(self):
        # Header
        hdr = tk.Frame(self, bg=COFFEE, height=64)
        hdr.pack(fill='x')
        hdr.pack_propagate(False)

        # Logo no header
        if LOGO_PATH.exists():
            try:
                img = Image.open(str(LOGO_PATH)).resize((40,40))
                self._hdr_logo = ImageTk.PhotoImage(img)
                tk.Label(hdr, image=self._hdr_logo, bg=COFFEE).pack(side='left', padx=(20,8), pady=12)
            except Exception:
                pass

        tk.Label(hdr, text='RH Control', bg=COFFEE, fg=CREME,
                 font=('Inter', 18, 'bold')).pack(side='left', pady=12)
        tk.Label(hdr, text='Totem de Ponto', bg=COFFEE, fg=CLAY,
                 font=('Inter', 11)).pack(side='left', padx=(8,0), pady=12)
        self.lbl_hora = tk.Label(hdr, bg=COFFEE, fg=CLAY, font=('Inter', 18, 'bold'))
        self.lbl_hora.pack(side='right', padx=24)

        # Corpo
        body = tk.Frame(self, bg=BG)
        body.pack(fill='both', expand=True)

        # ── Câmera ──
        cam_wrap = tk.Frame(body, bg=MAROON, width=530, height=396)
        cam_wrap.pack(side='left', fill='y')
        cam_wrap.pack_propagate(False)

        self.cam_label = tk.Label(cam_wrap, bg='#1a0a05',
                                   text='Iniciando câmera...', fg=CLAY, font=('Inter', 12))
        self.cam_label.pack(fill='both', expand=True)

        self.lbl_status = tk.Label(cam_wrap, text='Posicione o rosto na câmera',
                                    bg=COFFEE, fg=CREME, font=('Inter', 11), pady=8)
        self.lbl_status.pack(fill='x', side='bottom')

        # ── Controles ──
        right = tk.Frame(body, bg=BG, width=350)
        right.pack(side='left', fill='both', expand=True, padx=22, pady=18)
        right.pack_propagate(False)

        self.lbl_data = tk.Label(right, bg=BG, fg=LEATHER, font=('Inter', 10))
        self.lbl_data.pack(anchor='center', pady=(0,12))

        tk.Label(right, text='Colaborador Identificado', bg=BG,
                 fg=COFFEE, font=('Inter', 10, 'bold')).pack(anchor='w')
        self.lbl_nome = tk.Label(right, text='—', bg=CREME, fg=COFFEE,
                                  font=('Inter', 13, 'bold'),
                                  relief='flat', pady=10, padx=10, anchor='center', width=26)
        self.lbl_nome.pack(fill='x', pady=(4,16))

        self.btn_rec = tk.Button(
            right, text='📷   Reconhecer e Registrar',
            bg=LEATHER, fg=WHITE, activebackground=PEACH, activeforeground=WHITE,
            font=('Inter', 13, 'bold'), relief='flat', bd=0,
            cursor='hand2', pady=14, command=self._reconhecer
        )
        self.btn_rec.pack(fill='x', pady=(0,16))

        tk.Frame(right, bg=CLAY, height=1).pack(fill='x', pady=8)

        tk.Label(right, text='Último Registro', bg=BG,
                 fg=COFFEE, font=('Inter', 10, 'bold')).pack(anchor='w')
        ult = tk.Frame(right, bg=CREME, padx=12, pady=10)
        ult.pack(fill='x', pady=(4,16))
        self.lbl_ult_nome = tk.Label(ult, text='—', bg=CREME, fg=COFFEE,
                                      font=('Inter', 12, 'bold'), anchor='w')
        self.lbl_ult_nome.pack(fill='x')
        self.lbl_ult_tipo = tk.Label(ult, text='', bg=CREME, fg=LEATHER,
                                      font=('Inter', 10), anchor='w')
        self.lbl_ult_tipo.pack(fill='x')
        self.lbl_ult_hora = tk.Label(ult, text='', bg=CREME, fg='#888',
                                      font=('Inter', 9), anchor='w')
        self.lbl_ult_hora.pack(fill='x')

        self.lbl_enc = tk.Label(right, text='Carregando encodings...',
                                 bg=BG, fg='#aaa', font=('Inter', 9))
        self.lbl_enc.pack(anchor='w', side='bottom')

        # Footer
        ftr = tk.Frame(self, bg=COFFEE, height=32)
        ftr.pack(fill='x', side='bottom')
        ftr.pack_propagate(False)
        tk.Label(ftr, text='RH Control  •  Controle de Ponto por Reconhecimento Facial',
                 bg=COFFEE, fg=CLAY, font=('Inter', 9)).pack(expand=True)

    # ── Relógio ────────────────────────────────────────────
    def _tick(self):
        now = datetime.now()
        self.lbl_hora.config(text=now.strftime('%H:%M:%S'))
        self.lbl_data.config(text=now.strftime('%A, %d de %B de %Y').capitalize())
        self.after(1000, self._tick)

    # ── Câmera ─────────────────────────────────────────────
    def _iniciar_camera(self):
        self.cap = cv2.VideoCapture(CAM_INDEX)
        if not self.cap.isOpened():
            self.lbl_status.config(text='⚠  Câmera não encontrada', bg='#C62828')
            return
        self._loop_camera()

    def _loop_camera(self):
        if self.cap and self.cap.isOpened():
            ret, frame = self.cap.read()
            if ret:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                self._frame_rgb = rgb
                img = Image.fromarray(rgb).resize((530, 370), Image.LANCZOS)
                imgtk = ImageTk.PhotoImage(image=img)
                self.cam_label.config(image=imgtk, text='')
                self.cam_label.image = imgtk
        self.after(33, self._loop_camera)

    # ── Encodings ──────────────────────────────────────────
    def _carregar_encodings_async(self):
        def load():
            enc   = carregar_encodings()
            total = sum(len(v) for v in enc.values())
            self.encodings = enc
            self.after(0, lambda: self.lbl_enc.config(
                text=f'✓ {len(enc)} funcionário(s) | {total} foto(s)' if enc
                     else '⚠ Nenhuma foto cadastrada'))
        threading.Thread(target=load, daemon=True).start()

    # ── Reconhecimento ─────────────────────────────────────
    def _reconhecer(self):
        if self._reconhecendo: return
        if self._frame_rgb is None:
            popup(self, '⚠  Câmera', 'Câmera não disponível.', '#C62828')
            return
        if not self.encodings:
            popup(self, '⚠  Atenção', 'Nenhum rosto cadastrado no sistema.', PEACH)
            return
        self._reconhecendo = True
        self.btn_rec.config(state='disabled', text='🔍  Reconhecendo...')
        self.lbl_status.config(text='Processando rosto...', bg=LEATHER)
        snap = self._frame_rgb.copy()
        threading.Thread(target=self._processar, args=(snap,), daemon=True).start()

    def _processar(self, frame):
        try:
            locs = face_recognition.face_locations(frame)
            encs = face_recognition.face_encodings(frame, locs)
            if not encs:
                self.after(0, lambda: self._resultado(None, 'Nenhum rosto detectado na câmera'))
                return
            enc_frame = encs[0]
            melhor_id, melhor_dist = None, float('inf')
            for fid, enc_list in self.encodings.items():
                dists = face_recognition.face_distance(enc_list, enc_frame)
                d = float(np.min(dists))
                if d < melhor_dist:
                    melhor_dist, melhor_id = d, fid
            if melhor_id is None or melhor_dist > TOLERANCE:
                self.after(0, lambda: self._resultado(None, 'Rosto não reconhecido'))
                return
            data = registrar_api(melhor_id)
            self.after(0, lambda: self._resultado(data, None))
        except requests.exceptions.ConnectionError:
            self.after(0, lambda: self._resultado(None,
                'Sem conexão com o servidor.\nVerifique se o RH Control está rodando.'))
        except Exception as e:
            self.after(0, lambda: self._resultado(None, str(e)))

    def _resultado(self, data, erro):
        self._reconhecendo = False
        self.btn_rec.config(state='normal', text='📷   Reconhecer e Registrar')
        if erro:
            self.lbl_nome.config(text='Não identificado', fg='#C62828')
            self.lbl_status.config(text='Não reconhecido — tente novamente', bg='#C62828')
            popup(self, '❌  Não Reconhecido', erro, '#C62828', dur=4)
            self.after(3000, lambda: self.lbl_status.config(
                text='Posicione o rosto na câmera', bg=COFFEE))
            return
        nome  = data.get('nome', '—')
        tipo  = data.get('tipo_label', '—')
        hora  = data.get('hora', '—')
        data_ = data.get('data', datetime.now().strftime('%d/%m/%Y'))
        self.lbl_nome.config(text=nome, fg=COFFEE)
        self.lbl_status.config(text=f'✓  {tipo} registrada às {hora}', bg='#2E7D32')
        self.lbl_ult_nome.config(text=nome)
        self.lbl_ult_tipo.config(text=tipo)
        self.lbl_ult_hora.config(text=f'{hora}  —  {data_}')
        popup(self, '✅  Ponto Registrado',
              f'Ponto — {tipo} — registrado\nàs {hora} do dia {data_}', '#2E7D32', dur=5)
        self.after(3500, lambda: self.lbl_status.config(
            text='Posicione o rosto na câmera', bg=COFFEE))

    def _fechar(self):
        if self.cap: self.cap.release()
        self.destroy()

if __name__ == '__main__':
    PontoApp().mainloop()
