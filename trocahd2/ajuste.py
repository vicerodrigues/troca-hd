"""Ajuste do espectro da mistura como combinação não negativa dos espectros dos isotopólogos: o ajuste de uma injeção,
o ajuste em série de um teste inteiro, as medidas de qualidade (R² não centrado, χ² reduzido, resíduos padronizados)
e as grandezas derivadas (φ, ADC, binomial e a probabilidade p de cada isotopólogo)."""
from __future__ import annotations

from dataclasses import dataclass, field
from math import comb

import numpy as np
from scipy.optimize import brentq, lsq_linear, minimize_scalar, nnls

from .nucleo import PADRAO, Config, Ion, binomial, corrige_c13, linhas_intacto, partes_matriz, prepara

K_TETO = 2.0     # teto de cada fração: o íon intacto do d_n não passa da intensidade medida ali + K_TETO·σ de medida


@dataclass
class Resultado:
    ion: Ion
    x: np.ndarray                 # % molar de d0..dn (soma 100)
    a: np.ndarray                 # coeficientes na escala do íon molecular do d0
    y: np.ndarray                 # espectro da mistura sem 13C
    yhat: np.ndarray
    sigma: np.ndarray | None = None
    cfg: Config = PADRAO
    M: np.ndarray | None = None
    fat: np.ndarray | None = None
    extra: dict = field(default_factory=dict)

    @property
    def res(self) -> np.ndarray:
        return self.y - self.yhat

    @property
    def r2_nc(self) -> float:
        """R² não centrado, 1 − Σr²/Σy²: a fração do sinal reproduzida."""
        return float(1.0 - np.sum(self.res ** 2) / np.sum(self.y ** 2))

    @property
    def r2_centrado(self) -> float:
        """R² centrado, 1 − Σr²/Σ(y − ȳ)²."""
        return float(1.0 - np.sum(self.res ** 2) / (self.y.size * self.y.var()))

    @property
    def n_ativos(self) -> int:
        return int(np.sum(self.a > 0))

    @property
    def gl(self) -> int:
        n = int(np.sum(self.extra["ativa"])) if "ativa" in self.extra else self.y.size
        return int(n - self.n_ativos)

    @property
    def residuo_padronizado(self) -> np.ndarray | None:
        return None if self.sigma is None else self.res / self.sigma

    @property
    def chi2(self) -> float:
        return float("nan") if self.sigma is None else float(np.sum(self.residuo_padronizado ** 2))

    @property
    def chi2_red(self) -> float:
        return self.chi2 / max(self.gl, 1)

    @property
    def phi(self) -> float:
        """D médio por molécula."""
        return float(self.x @ np.arange(self.x.size) / 100.0)

    @property
    def adc(self) -> float:
        """Teor médio de deutério (average deuterium content), % das posições."""
        return 100.0 * self.phi / self.ion.nH

    @property
    def binomial(self) -> np.ndarray:
        return binomial(self.ion.nH, self.adc / 100.0)

    @property
    def p_binomial(self) -> np.ndarray:
        return p_binomial(self.x, self.adc / 100.0)

    def chi2_red_com(self, ruido) -> float:
        """χ² reduzido com outro modelo de ruído (p. ex., o ruído medido das referências, como diagnóstico)."""
        s = ruido.sigma(self.y, np.clip(self.yhat, 0, None), g=self.extra.get("g"))
        at = np.asarray(self.extra.get("ativa", np.ones(self.y.size, bool)), bool)
        return float(np.sum((self.res[at] / s[at]) ** 2) / max(self.gl, 1))

    def resumo(self) -> dict:
        return dict(x=[round(float(v), 4) for v in self.x], phi=self.phi, adc=self.adc, r2_nc=self.r2_nc,
                    r2_centrado=self.r2_centrado, chi2_red=self.chi2_red, gl=self.gl, n_ativos=self.n_ativos,
                    cfg=self.cfg.nome)


def p_binomial(x, p_ref: float) -> np.ndarray:
    """Para cada d_k, a probabilidade p com que a binomial reproduz x_k sozinha: C(n,k)·p^k·(1 − p)^(n − k) = x_k/100
    (a raiz mais próxima de p_ref; NaN se x_k passa do máximo da binomial, em p = k/n). Com todos os p_k iguais a
    distribuição é binomial (D ao acaso); a dispersão dos p_k mede o afastamento."""
    x = np.asarray(x, float) / 100.0
    n = x.size - 1
    out = np.full(n + 1, np.nan)
    for k in range(n + 1):
        v = x[k]
        if v <= 0:
            continue
        if k == 0:
            out[k] = 1.0 - v ** (1.0 / n)
            continue
        if k == n:
            out[k] = v ** (1.0 / n)
            continue
        g = lambda p, k=k, v=v: comb(n, k) * p ** k * (1 - p) ** (n - k) - v
        pk = k / n
        if g(pk) < 0:
            continue
        raizes = []
        if g(1e-12) < 0:
            raizes.append(brentq(g, 1e-12, pk))
        if g(1 - 1e-12) < 0:
            raizes.append(brentq(g, pk, 1 - 1e-12))
        if raizes:
            out[k] = min(raizes, key=lambda r: abs(r - p_ref))
    return out


# --------------------------------------------------------------------------------------------------- ajuste
def resolve(M: np.ndarray, y: np.ndarray, sigma: np.ndarray | None = None, metodo: str = "nnls",
            ub: np.ndarray | None = None) -> np.ndarray:
    """Coeficientes a ≥ 0 que minimizam Σ((y − M·a)/σ)² (σ = 1 sem ponderação). metodo "mq" = sem restrição.
    Com `ub`, também a ≤ ub (mínimos quadrados com limites, BVLS)."""
    w = np.ones_like(y) if sigma is None else 1.0 / np.asarray(sigma, float)
    A, b = M * w[:, None], y * w
    if metodo == "nnls":
        if ub is not None and np.any(np.isfinite(ub)):
            return lsq_linear(A, b, bounds=(np.zeros(A.shape[1]), np.asarray(ub, float)), method="bvls").x
        return nnls(A, b, maxiter=50 * A.shape[1])[0]
    if metodo == "mq":
        return np.linalg.lstsq(A, b, rcond=None)[0]
    raise ValueError(f"método desconhecido: {metodo}")


def ajusta(ph_bruto, pm_bruto, ion: Ion, cfg: Config = PADRAO, ruido=None, pd_bruto=None, n_irls: int = 3,
           prep=None) -> Resultado:
    """Cadeia completa para uma injeção: 13C, matriz, ajuste (ponderado se cfg.ponderado e houver ruído) e %.
    Sem ponderação é o ajuste comum, sem peso; com `ruido`, o χ² e os resíduos padronizados são avaliados com ele."""
    ph, fat, M = prep if prep is not None else prepara(ph_bruto, ion, cfg, pd_bruto)
    y = corrige_c13(pm_bruto, ion, cfg.p13c, cfg.c13_exata)
    _, g, ativa = partes_matriz(M, ion)

    def sig(a=None):
        mu = np.clip(y if a is None else M @ a, 0, None)
        s = ruido.sigma(y, mu, g=g)
        return np.where(ativa, s, np.inf)            # m/z sem intensidade prevista não entram no ajuste nem no χ²

    sigma = None
    if cfg.ponderado and ruido is not None:
        # teto físico: as contribuições são todas ≥ 0, então a que o d_n põe no seu íon intacto (m/z m_n) não passa
        # da intensidade medida ali, mais K_TETO desvios do ruído de medida
        rows = linhas_intacto(ion)
        mp = M[rows, np.arange(M.shape[1])]
        sm = np.sqrt((ruido.s0 * np.clip(y, 0, None).sum()) ** 2 + (ruido.rho * np.clip(y[rows], 0, None)) ** 2)
        ub = np.where(mp > 0, (np.clip(y[rows], 0, None) + K_TETO * sm) / np.where(mp > 0, mp, 1.0), np.inf)
        sigma = sig()
        a = resolve(M, y, sigma, cfg.metodo, ub)
        for _ in range(max(n_irls - 1, 0)):          # σ pelo espectro ajustado (evita o viés de pesar pelo medido)
            sigma = sig(a)
            a = resolve(M, y, sigma, cfg.metodo, ub)
    else:
        a = resolve(M, y, None, cfg.metodo)
        if ruido is not None:                         # ajuste sem peso, com χ² avaliado com o ruído
            sigma = sig(a)
    soma = a.sum()
    x = 100.0 * a / soma if soma != 0 else np.full(a.size, np.nan)
    return Resultado(ion=ion, x=x, a=a, y=y, yhat=M @ a, sigma=sigma, cfg=cfg, M=M, fat=fat,
                     extra=dict(g=g, ativa=ativa))


def ajusta_serie(ph_bruto, lista_pm, ion: Ion, cfg: Config = PADRAO, ruido_ref=None, pd_bruto=None,
                 n_iter: int = 8):
    """O ajuste em série: todas as injeções de um teste ajustadas com pesos 1/σ², com a função de variância estimada
    dos próprios resíduos (ruido.estima_residuos: ruído de medida em todas as m/z e erro do modelo nas m/z que recebem
    fragmentos); o ruído medido das referências (ruido_ref, de ruido.ruido_minimo) entra como mínimo do ruído de
    medida. Itera ajuste → variância → ajuste até a variância parar de mudar, a partir de duas partidas, e fica a de
    maior verossimilhança. Devolve (resultados, variância)."""
    from .ruido import ModeloRuido, estima_residuos, nll_residuos
    c = cfg.com(ponderado=True)
    prep = prepara(ph_bruto, ion, c, pd_bruto)

    def parou(a, b):
        return all(abs(np.log(max(getattr(a, k), 1e-12) / max(getattr(b, k), 1e-12))) < 1e-3
                   for k in ("s0", "rho", "s_mod", "rho_mod"))

    def itera(res):
        var = None
        for _ in range(n_iter):
            novo = estima_residuos(res, minimo=ruido_ref, origem="resíduos do teste")
            res = [ajusta(ph_bruto, pm, ion, c, novo, prep=prep) for pm in lista_pm]
            if var is not None and parou(novo, var):
                var = novo
                break
            var = novo
        return res, var, nll_residuos(res, var)

    # duas partidas: ajuste sem peso e ajuste com ruído de medida de 1 % e erro de modelo de 5 % nos fragmentos; fica a
    # de maior verossimilhança (a iteração pode parar num ponto fixo de variância quase constante)
    partidas = [[ajusta(ph_bruto, pm, ion, c.com(ponderado=False), None, prep=prep) for pm in lista_pm],
                [ajusta(ph_bruto, pm, ion, c, ModeloRuido(1e-5, 0.01, s_mod=1e-5, rho_mod=0.05), prep=prep)
                 for pm in lista_pm]]
    melhor = min((itera(p) for p in partidas), key=lambda t: t[2])
    return melhor[0], melhor[1]


# ---------------------------------------------------------------------------------------- fator de perda de D
def perfil_fator(ph_bruto, lista_pm, ion: Ion, cfg: Config, ruido, grade=None) -> dict:
    """χ² total (soma das injeções, ajuste ponderado) em função do fator f, com f comum às injeções (mínimos
    quadrados separáveis: f não linear, os d_n lineares). Devolve a grade, o perfil, o mínimo refinado e o
    intervalo de 95 % com o χ² escalado pelo χ² reduzido do mínimo (para não subestimar quando há erro de modelo)."""
    grade = np.round(np.arange(0.30, 1.0001, 0.01), 4) if grade is None else np.asarray(grade)

    def chi2_total(f):
        c = cfg.com(f=float(f), ponderado=True)
        pr = prepara(ph_bruto, ion, c)
        tot, gl = 0.0, 0
        for pm in lista_pm:
            r = ajusta(ph_bruto, pm, ion, c, ruido, prep=pr)
            tot += r.chi2
            gl += r.gl
        return tot, gl

    perf = np.array([chi2_total(f)[0] for f in grade])
    k = int(np.argmin(perf))
    lo, hi = grade[max(k - 1, 0)], grade[min(k + 1, len(grade) - 1)]
    if hi > lo:
        op = minimize_scalar(lambda f: chi2_total(f)[0], bounds=(lo, hi), method="bounded",
                             options=dict(xatol=1e-4))
        f_min, c2_min = float(op.x), float(op.fun)
    else:
        f_min, c2_min = float(grade[k]), float(perf[k])
    gl = chi2_total(f_min)[1]
    escala = max(c2_min / max(gl, 1), 1.0)
    dentro = grade[(perf - c2_min) / escala <= 3.84]
    return dict(grade=grade.tolist(), chi2=perf.tolist(), f=f_min, chi2_min=c2_min, gl=gl, chi2_red=c2_min / max(gl, 1),
                ic95=[float(dentro.min()), float(dentro.max())] if dentro.size else [np.nan, np.nan],
                no_limite=bool(k in (0, len(grade) - 1)))


__all__ = ["Resultado", "ajusta", "ajusta_serie", "resolve", "p_binomial", "perfil_fator", "K_TETO"]
