"""Linha de comando do troca-hd: frações dos isotopólogos pelo ajuste em série.

Exemplos:
  python -m trocahd2 --ion 3 8 36 53 --ref R1.D R2.D --mistura 01.D 02.D 03.D --janela 6.70 6.95
                     --linha-base 6.40 6.60 --saida resultados.xlsx
  python -m trocahd2 --ion 3 8 36 53 --ref R1.xls R2.xls --mistura 01.xls 02.xls --sem-peso

Arquivos aceitos: DATA.MS do ChemStation (o arquivo ou a pasta .D; pico somado na --janela, menos a média das
varreduras da --linha-base), .xls exportado do ChemStation (área, m/z), .xlsx (cabeçalho + uma coluna de
intensidades), .jdx (JCAMP-DX) e .csv/.txt (uma coluna, ou m/z e intensidade).
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

from .ajuste import ajusta, ajusta_serie
from .leitura import le_jcamp, le_xls_eic, le_xlsx_coluna, matriz_eic, recorta, soma_pico
from .nucleo import PADRAO, Ion
from .ruido import RUIDO_PADRAO, ruido_minimo


def le_espectro(arq: str, ion: Ion, janela=None, linha_base=None) -> np.ndarray:
    if os.path.isdir(arq) and os.path.exists(os.path.join(arq, "DATA.MS")):
        arq = os.path.join(arq, "DATA.MS")
    ext = os.path.splitext(arq)[1].lower()
    if ext == ".ms":
        if janela is None:
            raise SystemExit(f"{arq}: para o DATA.MS, informe a janela do pico com --janela t0 t1 (min)")
        t, _, E = matriz_eic(arq, ion.mz_min, ion.mz_max)
        y = soma_pico(t, E, janela, linha_base)
    elif ext == ".xlsx":
        y = le_xlsx_coluna(arq)
    elif ext == ".xls":
        _, mz, a = le_xls_eic(arq)
        y = recorta(mz, np.nan_to_num(a), ion.mz_min, ion.mz_max)
    elif ext in (".jdx", ".jcamp"):
        j = le_jcamp(arq)
        y = recorta(j["mz"], j["y"], ion.mz_min, ion.mz_max)
    else:
        L = [l.replace(";", ",").split(",") for l in open(arq, encoding="utf-8") if l.strip() and l[0] not in "#"]
        try:
            L = [[float(v) for v in l] for l in L]
        except ValueError:
            L = [[float(v) for v in l] for l in L[1:]]
        A = np.array(L)
        y = A[:, 0] if A.shape[1] == 1 else recorta(A[:, 0], A[:, 1], ion.mz_min, ion.mz_max)
    if len(y) != ion.nP:
        raise SystemExit(f"{arq}: {len(y)} valores, esperados {ion.nP} (m/z {ion.mz_min}–{ion.mz_max})")
    return np.asarray(y, float)


def grava_xlsx(saida: str, nomes, resultados, ruido):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Resultados"
    n = resultados[0].x.size
    ws.append(["Mistura"] + [f"d{i}" for i in range(n)] + ["phi", "ADC (%)", "R2 (1-Sr2/Sy2)", "chi2 red"])
    for nm, r in zip(nomes, resultados):
        c2 = r.chi2_red_com(ruido) if ruido is not None else None
        ws.append([nm] + [float(v) for v in r.x] + [r.phi, r.adc, r.r2_nc, c2])
    for nm, r in zip(nomes, resultados):
        w = wb.create_sheet(os.path.splitext(os.path.basename(os.path.normpath(nm)))[0][:28] or "mistura")
        w.append(["Isotopólogo", "Fração (%)", "Binomial (%)", "p da binomial"])
        for i, (x, b, p) in enumerate(zip(r.x, r.binomial, r.p_binomial)):
            w.append([f"d{i}", float(x), float(b), None if np.isnan(p) else float(p)])
    wb.save(saida)


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m trocahd2", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ion", nargs=4, type=int, metavar=("nC", "nH", "mz_min", "mz_max"), required=True)
    ap.add_argument("--ref", nargs="+", required=True, help="espectro(s) do d0; com mais de um, usa a média")
    ap.add_argument("--mistura", nargs="+", required=True, help="as injeções do teste")
    ap.add_argument("--perdeuterado", help="espectro do composto perdeuterado (fatores de perda tirados dele)")
    ap.add_argument("--f", type=float, default=None, help="fator de perda de D (padrão 0,65)")
    ap.add_argument("--forma", choices=("constante", "potencia"), default="constante")
    ap.add_argument("--c13-exata", action="store_true", help="correção do 13C pela binomial exata")
    ap.add_argument("--sem-peso", action="store_true", help="ajuste comum, sem peso e injeção a injeção (comparação)")
    ap.add_argument("--janela", nargs=2, type=float, metavar=("t0", "t1"),
                    help="DATA.MS: varreduras do pico, t0 ≤ t < t1 (min)")
    ap.add_argument("--linha-base", nargs=2, type=float, metavar=("t0", "t1"),
                    help="DATA.MS: varreduras sem o composto, cuja média é descontada do pico")
    ap.add_argument("--saida", help="arquivo .xlsx de resultados")
    a = ap.parse_args(argv)
    ion = Ion(*a.ion)
    for av in ion.avisos():
        print("aviso:", av)
    cfg = PADRAO.com(c13_exata=a.c13_exata, forma_f=a.forma, f=a.f if a.f is not None else PADRAO.f)
    le = lambda arq: le_espectro(arq, ion, a.janela, a.linha_base)  # noqa: E731
    refs = [le(r) for r in a.ref]
    ph = np.mean(refs, axis=0)
    pd = le(a.perdeuterado) if a.perdeuterado else None
    ys = [le(arq) for arq in a.mistura]
    ruido = ruido_minimo(refs, "referências da linha de comando")
    if ruido is RUIDO_PADRAO:
        print("aviso: uma referência só; mínimo do ruído de medida = ruído típico (s0 = 1e-5, ρ = 1 %)")
    else:
        print(f"ruído das referências: s0 = {ruido.s0:.2e}, ρ = {ruido.rho:.3f}")
    if a.sem_peso:
        res = [ajusta(ph, y, ion, cfg, ruido, pd_bruto=pd) for y in ys]
        print("ajuste sem peso, injeção a injeção (só para comparação)")
    else:
        res, var = ajusta_serie(ph, ys, ion, cfg, ruido, pd_bruto=pd)
        print(f"ajuste em série: ruído de medida s0 = {var.s0:.2e}, ρ = {var.rho:.3f}; erro do modelo nas m/z com "
              f"fragmentos s = {var.s_mod:.1e}, ρ = {var.rho_mod:.3f}")
    print("mistura".ljust(28) + " ".join(f"{'d' + str(i):>6s}" for i in range(ion.nH + 1)) + "    ADC     R²   χ²red")
    for arq, r in zip(a.mistura, res):
        print(os.path.basename(os.path.normpath(arq))[:27].ljust(28) + " ".join(f"{v:6.2f}" for v in r.x)
              + f"  {r.adc:5.1f}  {r.r2_nc:.4f}  {r.chi2_red_com(ruido):6.1f}")
    if a.saida:
        grava_xlsx(a.saida, a.mistura, res, ruido)
        print("gravado:", a.saida)


if __name__ == "__main__":
    main()
