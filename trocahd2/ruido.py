"""Modelo de ruído do espectro e função de variância do ajuste em série.

Ruído de medida, estimado das injeções de referência repetidas (R1, R2, R3) de cada teste:
σ_j² = (s0·S)² + (ρ·μ_j)²
  S  = soma do espectro na faixa de m/z (escala da injeção),
  μ_j = intensidade esperada na m/z j,
  s0 = piso, como fração da soma (ruído de fundo e de integração, igual em todas as m/z),
  ρ  = termo proporcional (variação relativa de cada íon entre injeções).
Os dois parâmetros saem por máxima verossimilhança das diferenças entre referências normalizadas à mesma soma:
para duas referências u e v (cada uma dividida pela sua soma), d = u − v tem variância 2·(s0² + ρ²·μ²), μ = (u + v)/2.
No ajuste em série, a função de variância soma a esse ruído um erro do modelo (s_mod, ρ_mod) nas m/z que recebem
fragmentos, estimado dos resíduos (estima_residuos).
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import numpy as np
from scipy.optimize import minimize


@dataclass(frozen=True)
class ModeloRuido:
    """σ_j² = (s0·S)² + (ρ·μ_j)²                [ruído de medida, em todas as m/z]
            + g_j·[(s_mod·S)² + (ρ_mod·μ_j)²]   [erro do modelo, nas m/z que recebem fragmentos]
    g_j = 1 nas m/z que recebem algum fragmento (ou massa copiada do d0) e 0 nas que só têm o íon intacto de um
    isotopólogo (no propano, m/z 51 e 52: d7 e d8). Sem g, o erro do modelo vale em todas as m/z."""
    s0: float
    rho: float
    n_pares: int = 0
    n_pontos: int = 0
    origem: str = ""
    s_mod: float = 0.0
    rho_mod: float = 0.0

    def sigma(self, y, mu, g=None) -> np.ndarray:
        """σ de cada m/z de um espectro y (escala pela soma de y) com intensidade esperada mu."""
        y = np.asarray(y, float)
        S = float(np.clip(y, 0, None).sum())
        mu = np.clip(np.asarray(mu, float), 0, None)
        g = np.ones_like(mu) if g is None else np.asarray(g, float)
        return np.sqrt((self.s0 * S) ** 2 + (self.rho * mu) ** 2 + g * ((self.s_mod * S) ** 2 + (self.rho_mod * mu) ** 2))

    def como_dict(self) -> dict:
        return dict(s0=self.s0, rho=self.rho, s_mod=self.s_mod, rho_mod=self.rho_mod, n_pares=self.n_pares,
                    n_pontos=self.n_pontos, origem=self.origem)


def diferencas(grupos) -> tuple[np.ndarray, np.ndarray, int]:
    """grupos: lista de listas de espectros repetidos (cada lista = referências de um teste). Devolve d e μ de
    todos os pares, normalizados à soma, e o número de pares."""
    D, MU, n = [], [], 0
    for g in grupos:
        g = [np.asarray(e, float) for e in g if e is not None and np.nansum(e) > 0]
        for u, v in combinations(g, 2):
            u, v = u / u.sum(), v / v.sum()
            D.append(u - v)
            MU.append(0.5 * (u + v))
            n += 1
    if not D:
        return np.array([]), np.array([]), 0
    return np.concatenate(D), np.concatenate(MU), n


S0_MIN = 2e-6      # piso numérico do ruído (fração da soma): espectros com zeros exatos levariam s0 a zero


def estima(grupos, origem: str = "", s0_min: float = S0_MIN) -> ModeloRuido:
    """Máxima verossimilhança gaussiana de (s0, ρ) a partir dos pares de referências, com s0 ≥ s0_min (sem o piso,
    m/z com zero nas duas referências levam s0 a zero e o ajuste ponderado a pesos infinitos)."""
    d, mu, n = diferencas(grupos)
    if n == 0:
        raise ValueError("sem pares de referências")
    mu = np.clip(mu, 0, None)

    def nll(th):
        s0, rho = np.exp(th)
        s0 = max(s0, s0_min)
        v = 2.0 * (s0 ** 2 + (rho * mu) ** 2)
        return 0.5 * np.sum(np.log(v) + d ** 2 / v)

    melhor = None
    for s0 in (1e-4, 1e-3, 1e-2):
        for rho in (1e-3, 1e-2, 1e-1):
            r = minimize(nll, np.log([s0, rho]), method="Nelder-Mead", options=dict(xatol=1e-6, fatol=1e-9,
                                                                                    maxiter=4000))
            if melhor is None or r.fun < melhor.fun:
                melhor = r
    s0, rho = np.exp(melhor.x)
    return ModeloRuido(float(max(s0, s0_min)), float(rho), n_pares=n, n_pontos=int(d.size), origem=origem)


def _pontos(resultados):
    """Resíduos, μ e g das linhas ativas de todos os ajustes, normalizados pela soma de cada espectro."""
    R, MU, G = [], [], []
    for r in resultados:
        S = float(np.clip(r.y, 0, None).sum())
        at = np.asarray(r.extra.get("ativa", np.ones(r.y.size, bool)), bool)
        R.append(r.res[at] / S)
        MU.append(np.clip(r.yhat, 0, None)[at] / S)
        G.append(np.asarray(r.extra.get("g", np.ones(r.y.size)), float)[at])
    return np.concatenate(R), np.concatenate(MU), np.concatenate(G)


RUIDO_PADRAO = ModeloRuido(1e-5, 0.01, origem="padrão: ruído típico das referências repetidas (s0 = 1e-5 da soma, "
                                              "ρ = 1 %), para testes sem referências repetidas")


def ruido_minimo(refs, origem: str = "") -> ModeloRuido:
    """Mínimo do ruído de medida no ajuste em série: o ruído das referências repetidas do próprio teste ou, com menos
    de duas referências, o ruído típico RUIDO_PADRAO (ρ ≈ 1 %, s0 ≈ 10⁻⁵ da soma)."""
    refs = [np.asarray(r, float) for r in refs if r is not None]
    return estima([refs], origem) if len(refs) >= 2 else RUIDO_PADRAO


def estima_residuos(resultados, minimo: ModeloRuido | None = None, origem: str = "") -> ModeloRuido:
    """Função de variância estimada por máxima verossimilhança dos resíduos de um conjunto de ajustes:
    r_j/S ~ N(0, s0² + ρ²·μ_j² + g_j·(s_mod² + ρ_mod²·μ_j²)) (μ em fração da soma). (s0, ρ) é o ruído de medida, em
    todas as m/z, com o ruído das referências (`minimo`) como piso; (s_mod, ρ_mod) é o erro do modelo (fragmentação,
    fator de perda, espécies co-eluídas), nas m/z que recebem fragmentos: o íon intacto de um isotopólogo que nenhum
    fragmento alcança (d7 e d8 no propano) só tem ruído de medida."""
    d, mu, g = _pontos(resultados)
    lo0 = max(S0_MIN, minimo.s0 if minimo else 0.0)
    lor = minimo.rho if minimo else 0.0

    def par(th):
        return max(np.exp(th[0]), lo0), max(np.exp(th[1]), lor), np.exp(th[2]), np.exp(th[3])

    def nll(th):
        s0, rho, sm, rm = par(th)
        v = s0 ** 2 + (rho * mu) ** 2 + g * (sm ** 2 + (rm * mu) ** 2)
        return 0.5 * np.sum(np.log(v) + d ** 2 / v)

    melhor = None
    for s0 in (1e-5, 1e-4):
        for rho in (5e-3, 3e-2):
            for sm in (1e-6, 1e-4, 1e-3):
                for rm in (1e-3, 5e-2, 2e-1):
                    r = minimize(nll, np.log([s0, rho, sm, rm]), method="Nelder-Mead",
                                 options=dict(xatol=1e-5, fatol=1e-8, maxiter=4000))
                    if melhor is None or r.fun < melhor.fun:
                        melhor = r
    s0, rho, sm, rm = par(melhor.x)
    return ModeloRuido(float(s0), float(rho), n_pares=len(resultados), n_pontos=int(d.size),
                       origem=origem or "resíduos dos ajustes", s_mod=float(sm), rho_mod=float(rm))


def nll_residuos(resultados, modelo: ModeloRuido) -> float:
    """Menos o log da verossimilhança gaussiana dos resíduos (linhas ativas, normalizados pela soma de cada espectro)
    com o modelo de variância dado; compara soluções do ajuste em série com partidas diferentes."""
    d, mu, g = _pontos(resultados)
    v = modelo.s0 ** 2 + (modelo.rho * mu) ** 2 + g * (modelo.s_mod ** 2 + (modelo.rho_mod * mu) ** 2)
    return float(0.5 * np.sum(np.log(v) + d ** 2 / v))


def variancia_por_faixa(grupos, nfaixas: int = 10) -> dict:
    """Variância empírica das diferenças por faixa de μ (para o gráfico do modelo de ruído)."""
    d, mu, n = diferencas(grupos)
    ok = mu > 0
    d, mu = d[ok], mu[ok]
    bordas = np.quantile(mu, np.linspace(0, 1, nfaixas + 1))
    out = []
    for a, b in zip(bordas[:-1], bordas[1:]):
        s = (mu >= a) & (mu <= b)
        if s.sum() >= 5:
            out.append(dict(mu=float(np.median(mu[s])), sd=float(np.sqrt(np.mean(d[s] ** 2) / 2)), n=int(s.sum())))
    return dict(faixas=out, n_pares=n)


__all__ = ["ModeloRuido", "estima", "estima_residuos", "nll_residuos", "ruido_minimo", "RUIDO_PADRAO", "diferencas",
           "variancia_por_faixa", "S0_MIN"]
