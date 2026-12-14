"""Leitura dos espectros: arquivo binário DATA.MS do ChemStation (integração do pico com linha de base), planilhas de
áreas por m/z (.xls exportado do ChemStation, .xlsx com uma coluna) e espectros JCAMP-DX."""
from __future__ import annotations

import re
import struct

import numpy as np


def le_data_ms(arquivo):
    """Binário DATA.MS do ChemStation (MSD, 'GC / MS Data File'): (t em min, lista de (m/z, abundância) por varredura).
    Abundância empacotada em 16 bits: mantissa de 14 bits × 8^(expoente de 2 bits)."""
    with open(arquivo, "rb") as fh:
        dados = fh.read()
    nscans = struct.unpack(">H", dados[0x142:0x144])[0] if dados[4:6] == b"GC" else \
        struct.unpack(">H", dados[0x118:0x11A])[0]
    pos = 2 * struct.unpack(">H", dados[0x10A:0x10C])[0] - 2
    tempos, varreduras = [], []
    for _ in range(nscans):
        npos = pos + 2 * struct.unpack(">H", dados[pos:pos + 2])[0]
        t = struct.unpack(">I", dados[pos + 2:pos + 6])[0] / 60000.0
        npts = struct.unpack(">H", dados[pos + 12:pos + 14])[0]
        reg = np.frombuffer(dados, dtype=">u2", count=2 * npts, offset=pos + 18).reshape(-1, 2)
        mz = reg[:, 0] / 20.0
        ab = (reg[:, 1] & 0x3FFF).astype(float) * 8.0 ** (reg[:, 1] >> 14)
        tempos.append(t)
        varreduras.append((mz, ab))
        pos = npos
    return np.array(tempos), varreduras


def matriz_eic(arquivo, mz_min: int, mz_max: int):
    """Varreduras × m/z inteiras (soma de m/z − 0,3 a m/z + 0,7, a convenção dos EIC do ChemStation)."""
    t, sc = le_data_ms(arquivo)
    mz = np.arange(mz_min, mz_max + 1)
    E = np.zeros((len(t), len(mz)))
    for k, (m, a) in enumerate(sc):
        zi = np.floor(m + 0.3).astype(int)
        ok = (zi >= mz_min) & (zi <= mz_max)
        np.add.at(E[k], zi[ok] - mz_min, a[ok])
    return t, mz, E


def soma_pico(t, E, janela, linha_base=None):
    """Soma das varreduras com t em [janela[0], janela[1]) menos, se dada, a média das varreduras da janela de linha
    de base vezes o número de varreduras do pico."""
    sel = (t >= janela[0]) & (t < janela[1])
    s = E[sel].sum(0)
    if linha_base is not None:
        sb = (t >= linha_base[0]) & (t < linha_base[1])
        s = s - E[sb].mean(0) * sel.sum()
    return s


def le_xls_eic(arquivo):
    """Planilha .xls exportada do ChemStation com a área de cada EIC (coluna A) e a m/z (coluna B), rótulo em A1.
    Devolve (rótulo, m/z, áreas). Requer o pacote xlrd."""
    import xlrd
    sh = xlrd.open_workbook(arquivo).sheet_by_index(0)
    rot = str(sh.cell_value(0, 0)).strip()
    mz, area = [], []
    for r in range(1, sh.nrows):
        a, m = sh.cell_value(r, 0), sh.cell_value(r, 1)
        if m in ("", None):
            continue
        mz.append(float(m))
        area.append(float(a) if a not in ("", None) else np.nan)
    return rot, np.array(mz), np.array(area)


def le_xlsx_coluna(arquivo) -> np.ndarray:
    """Planilha .xlsx com um cabeçalho na 1ª linha e as intensidades de mz_min a mz_max na coluna A. Requer openpyxl."""
    import openpyxl
    ws = openpyxl.load_workbook(arquivo, data_only=True).worksheets[0]
    vals = [r[0] for r in ws.iter_rows(min_row=2, values_only=True)]
    return np.array([float(v) if v is not None else 0.0 for v in vals])


def le_jcamp(arquivo) -> dict:
    """Espectro de massas JCAMP-DX (tabela de picos XY..XY, como os do NIST). Devolve {'titulo', 'mz', 'y', 'cab'}."""
    txt = open(arquivo, encoding="latin-1").read()
    cab = dict(re.findall(r"##([^=]+)=\s*(.*)", txt))
    m = re.search(r"##PEAK TABLE=.*?\n(.*?)##END", txt, re.S)
    pares = re.findall(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", m.group(1))
    mz = np.array([float(a) for a, _ in pares])
    y = np.array([float(b) for _, b in pares])
    return dict(titulo=cab.get("TITLE", "").strip(), mz=mz, y=y, cab={k.strip(): v.strip() for k, v in cab.items()})


def recorta(mz, y, mz_min: int, mz_max: int) -> np.ndarray:
    """Vetor de intensidades nas m/z inteiras mz_min..mz_max (zero onde não há pico)."""
    out = np.zeros(mz_max - mz_min + 1)
    for m, v in zip(np.round(mz).astype(int), y):
        if mz_min <= m <= mz_max:
            out[m - mz_min] += v
    return out


__all__ = ["le_data_ms", "matriz_eic", "soma_pico", "le_xls_eic", "le_xlsx_coluna", "le_jcamp", "recorta"]
