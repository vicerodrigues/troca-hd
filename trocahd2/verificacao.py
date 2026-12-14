"""Verificação interna do troca-hd, com dados sintéticos.

Uso: python -m trocahd2.verificacao   (sai com código 0 se tudo confere)
"""
from __future__ import annotations

import sys

import numpy as np

from . import fragmentos, incerteza
from .ajuste import ajusta, ajusta_serie, resolve
from .nucleo import PADRAO, Ion, corrige_c13, prepara, reaplica_c13
from .ruido import ModeloRuido, ruido_minimo

IONS = {
    "propano": Ion(3, 8, 36, 53, "C3H8"),
    "isobutano C3H7+": Ion(3, 7, 36, 51, "C3H7+"),
    "isobutano": Ion(4, 10, 51, 69, "C4H10"),
    "benzeno": Ion(6, 6, 73, 85, "C6H6"),
    "tolueno": Ion(7, 8, 84, 102, "C7H8"),
}


def espectro_d0_aleatorio(ion: Ion, rng) -> np.ndarray:
    """Espectro de d0 plausível: perdas de H decrescentes abaixo do íon molecular, ~0 acima de M + 1."""
    y = np.zeros(ion.nP)
    j0 = ion.MMH - ion.mz_min
    for j in range(j0 + 1):
        y[j] = rng.uniform(0.05, 1.0) * (0.6 ** (j0 - j) if rng.random() < 0.7 else 1.0)
    y[j0] = 1.0
    if j0 + 1 < ion.nP:
        y[j0 + 1] = 0.033 * ion.nC
    return 1e6 * y


def verifica(verbose: bool = True) -> dict:
    rng = np.random.default_rng(2026)
    out = {}

    # 1) 13C exato: reaplicar e corrigir é a identidade
    ion = IONS["tolueno"]
    t = espectro_d0_aleatorio(ion, rng)
    out["c13_exato_ida_volta"] = float(np.max(np.abs(corrige_c13(reaplica_c13(t, ion), ion, exata=True) - t)) / t.max())

    # 2) recuperação sem ruído: mistura sintética com 13C, ajuste sem peso com o 13C exato
    rec = {}
    cfg = PADRAO.com(c13_exata=True)
    for nome in ("propano", "isobutano", "benzeno"):
        ion = IONS[nome]
        ph_med = reaplica_c13(espectro_d0_aleatorio(ion, rng), ion, cfg.p13c)
        _, _, M = prepara(ph_med, ion, cfg)
        x = rng.dirichlet(np.ones(ion.nH + 1))
        y = reaplica_c13(M @ x, ion, cfg.p13c)
        r = ajusta(ph_med, y, ion, cfg)
        rec[nome] = float(np.max(np.abs(r.x - 100 * x)))
    out["recuperacao_sem_ruido"] = rec

    # 3) ajuste em série de um teste sintético com ruído de 1 %: frações recuperadas e íon do perdeuterado no ruído
    ion = IONS["propano"]
    refs = [reaplica_c13(espectro_d0_aleatorio(ion, np.random.default_rng(7)), ion) * rng.normal(1, 0.01, ion.nP)
            for _ in range(2)]
    _, _, M = prepara(np.mean(refs, axis=0), ion, PADRAO)
    ruido = ModeloRuido(1e-5, 0.01)
    X = [np.array([90, 8, 1.5, 0.4, 0.1, 0, 0, 0, 0]), np.array([60, 30, 7, 2, 0.6, 0.2, 0.1, 0.05, 0.05]),
         np.array([35, 38, 17, 6, 2, 1, 0.5, 0.3, 0.2]), np.array([20, 35, 25, 11, 5, 2, 1, 0.5, 0.5])]
    ys = []
    for x in X:
        y = reaplica_c13(M @ (x / x.sum()), ion) * 1e2
        ys.append(y + rng.normal(0, ruido.sigma(y, y)))
    res, _ = ajusta_serie(np.mean(refs, axis=0), ys, ion, PADRAO, ruido_minimo(refs))
    out["serie_desvio_max"] = float(max(np.max(np.abs(r.x - 100 * x / x.sum())) for r, x in zip(res, X)))

    # 4) faixas por programação linear contêm a solução NNLS
    ion = IONS["propano"]
    ph = espectro_d0_aleatorio(ion, rng)
    _, _, M = prepara(ph, ion, PADRAO)
    x = rng.dirichlet(np.ones(9))
    y = M @ x * 1e3
    sig = 0.01 * y.max() * np.ones_like(y)
    yr = y + rng.normal(0, sig)
    a = resolve(M, yr, sig)
    fx = incerteza.faixas(M, yr, sig, k=2.0)
    xa = 100 * a / a.sum()
    out["faixas_contem_nnls"] = bool(np.all((fx["min"] <= xa + 1e-6) & (xa <= fx["max"] + 1e-6)))

    # 5) matriz hipergeométrica: colunas somam 1
    H = fragmentos.matriz_hipergeometrica(10, 7)
    out["hipergeometrica_colunas"] = float(np.max(np.abs(H.sum(0) - 1)))

    out["ok"] = bool(out["c13_exato_ida_volta"] < 1e-12 and max(rec.values()) < 1e-8
                     and out["serie_desvio_max"] < 1.0 and out["faixas_contem_nnls"]
                     and out["hipergeometrica_colunas"] < 1e-12)
    if verbose:
        for k, v in out.items():
            print(f"{k}: {v}")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if verifica()["ok"] else 1)
