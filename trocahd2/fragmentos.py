"""Do fragmento à molécula. Quando o íon analisado guarda K das N posições de H da molécula, sorteadas ao acaso
(D distribuídos ao acaso entre as posições, ou rearranjo completo no íon), a distribuição do fragmento é
f = H·d, com H[k, s] = C(s, k)·C(N − s, K − k)/C(N, K) (hipergeométrica). Com K < N há K + 1 equações para N + 1
incógnitas: a solução não é única. Aqui: uma solução central (NNLS com Σd = 100 e uma penalidade pequena de norma) e,
por programação linear, o mínimo e o máximo de cada d_s compatíveis com |H·d − f| ≤ tol (a menor tolerância
viável de uma lista)."""
from __future__ import annotations

from math import comb

import numpy as np
from scipy.optimize import linprog, nnls


def matriz_hipergeometrica(N: int, K: int) -> np.ndarray:
    H = np.zeros((K + 1, N + 1))
    for s in range(N + 1):
        for k in range(K + 1):
            if k <= s and K - k <= N - s:
                H[k, s] = comb(s, k) * comb(N - s, K - k) / comb(N, K)
    return H


def deconvolui(f, H: np.ndarray, tols=(0.3, 0.6, 1.0, 2.0, 4.0), penal: float = 0.02):
    """f em % (soma 100). Devolve (d central, faixas [N+1, 2], tolerância usada)."""
    f = np.asarray(f, float)
    n = H.shape[1]
    A = np.vstack([H, 10 * np.ones((1, n)), penal * np.eye(n)])
    b = np.concatenate([f, [1000.0], np.zeros(n)])
    d, _ = nnls(A, b)
    A_ub = np.vstack([H, -H])
    for tol in tols:
        b_ub = np.concatenate([f + tol, -(f - tol)])
        fx = np.full((n, 2), np.nan)
        ok = True
        for s in range(n):
            c = np.zeros(n)
            c[s] = 1.0
            lo = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=np.ones((1, n)), b_eq=[100.0], bounds=[(0, None)] * n,
                         method="highs")
            if not lo.success:
                ok = False
                break
            hi = linprog(-c, A_ub=A_ub, b_ub=b_ub, A_eq=np.ones((1, n)), b_eq=[100.0], bounds=[(0, None)] * n,
                         method="highs")
            fx[s] = (lo.fun, -hi.fun)
        if ok:
            return d, fx, tol
    return d, fx, float("nan")


def fragmenta(d, N: int, K: int) -> np.ndarray:
    """Distribuição do fragmento prevista para a distribuição d da molécula (D ao acaso)."""
    return matriz_hipergeometrica(N, K) @ np.asarray(d, float)


__all__ = ["matriz_hipergeometrica", "deconvolui", "fragmenta"]
