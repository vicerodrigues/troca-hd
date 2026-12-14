"""Incerteza das frações: Monte Carlo (ruído da injeção, ruído e escolha da referência, fator de perda de D) e faixas
de não unicidade por programação linear.

Faixas: para cada d_n, o mínimo e o máximo da fração x_n = a_n/Σa entre todas as soluções a ≥ 0 com
|y_j − (M·a)_j| ≤ k·σ_j em todas as m/z. É um problema linear-fracionário; com a troca de variáveis de
Charnes–Cooper (b = t·a, t = 1/Σa) vira um problema linear em (b, t):
    min/max b_n   sujeito a  Σb = 1,  |y_j·t − (M·b)_j| ≤ k·σ_j·t,  b ≥ 0,  t ≥ 0.
Se a caixa com o k pedido não tem solução (erro de modelo maior que o ruído), k é aumentado até a menor caixa
viável (× 1,2) e o k usado é registrado.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linprog

from .ajuste import ajusta
from .nucleo import Config, Ion


def _restricoes(M, y, sigma, k):
    sigma = np.asarray(sigma, float)
    ok = np.isfinite(sigma)                                 # m/z fora do ajuste (σ infinito) não restringem
    M, y, sigma = M[ok], np.asarray(y, float)[ok], sigma[ok]
    nP, n = M.shape
    # variáveis z = [b_0..b_{n-1}, t]
    A1 = np.hstack([-M, (y - k * sigma)[:, None]])        # y t − M b ≤ k σ t
    A2 = np.hstack([M, -(y + k * sigma)[:, None]])        # M b − y t ≤ k σ t
    A_ub = np.vstack([A1, A2])
    b_ub = np.zeros(2 * nP)
    A_eq = np.hstack([np.ones((1, n)), np.zeros((1, 1))])
    return A_ub, b_ub, A_eq, np.array([1.0])


def viavel(M, y, sigma, k) -> bool:
    A_ub, b_ub, A_eq, b_eq = _restricoes(M, y, sigma, k)
    r = linprog(np.zeros(M.shape[1] + 1), A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq,
                bounds=[(0, None)] * (M.shape[1] + 1), method="highs")
    return bool(r.success)


def k_minimo(M, y, sigma, k_max: float = 1e4) -> float:
    """Menor k (bisseção) com caixa viável."""
    lo, hi = 0.0, 1.0
    while not viavel(M, y, sigma, hi):
        lo, hi = hi, hi * 2
        if hi > k_max:
            return float("inf")
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        if viavel(M, y, sigma, mid):
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-3 * hi:
            break
    return hi


def faixas(M, y, sigma, k: float = 2.0) -> dict:
    """Faixa [min, max] (%) de cada x_n compatível com |r| ≤ k·σ."""
    kmin = k_minimo(M, y, sigma)
    k_usado = k if kmin <= k else 1.2 * kmin
    A_ub, b_ub, A_eq, b_eq = _restricoes(M, y, sigma, k_usado)
    n = M.shape[1]
    bounds = [(0, None)] * (n + 1)
    lo, hi = np.full(n, np.nan), np.full(n, np.nan)
    for j in range(n):
        c = np.zeros(n + 1)
        c[j] = 1.0
        r1 = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
        r2 = linprog(-c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
        if r1.success and r2.success:
            lo[j], hi[j] = 100 * r1.fun, -100 * r2.fun
    return dict(min=lo, max=hi, k_pedido=k, k_minimo=kmin, k_usado=k_usado)


def monte_carlo(refs, pm_bruto, ion: Ion, cfg: Config, ruido, n: int = 400, modo_ref: str = "media",
                f_faixa: tuple | None = None, seed: int = 1, devolve_amostras: bool = False,
                ruido_pesos=None) -> dict:
    """Distribuição das frações sob: ruído da injeção (modelo de ruído `ruido`, o medido), ruído de cada referência
    e, com modo_ref="sorteio", a escolha de uma das referências; com f_faixa=(a, b), f uniforme em [a, b]. O ajuste
    de cada réplica é ponderado por `ruido_pesos` (p. ex., a variância dos resíduos do teste) ou, sem ela, por `ruido`.
    Devolve mediana, percentis 2,5 e 97,5 e desvio padrão de cada x_n, de φ e do ADC."""
    pesos = ruido if ruido_pesos is None else ruido_pesos
    rng = np.random.default_rng(seed)
    refs = [np.asarray(r, float) for r in refs]
    pm = np.asarray(pm_bruto, float)
    X, PHI, ADC = [], [], []
    for _ in range(n):
        y = pm + rng.normal(0.0, ruido.sigma(pm, np.clip(pm, 0, None)))
        rr = [r + rng.normal(0.0, ruido.sigma(r, np.clip(r, 0, None))) for r in refs]
        ph = np.mean(rr, axis=0) if modo_ref == "media" else rr[rng.integers(len(rr))]
        c = cfg if f_faixa is None else cfg.com(f=float(rng.uniform(*f_faixa)))
        r = ajusta(ph, y, ion, c, pesos)
        X.append(r.x)
        PHI.append(r.phi)
        ADC.append(r.adc)
    X = np.array(X)
    out = dict(mediana=np.median(X, 0), p025=np.percentile(X, 2.5, 0), p975=np.percentile(X, 97.5, 0),
               dp=X.std(0, ddof=1), phi=(float(np.median(PHI)), float(np.percentile(PHI, 2.5)),
                                        float(np.percentile(PHI, 97.5))),
               adc=(float(np.median(ADC)), float(np.percentile(ADC, 2.5)), float(np.percentile(ADC, 97.5))), n=n)
    if devolve_amostras:
        out["amostras"] = X
    return out


__all__ = ["faixas", "k_minimo", "viavel", "monte_carlo"]
