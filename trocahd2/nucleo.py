"""Núcleo do método: o íon (ou aglomerado de íons), a correção do 13C, os fatores de perda de D e a matriz de espectros
dos isotopólogos d0..dn construída a partir do espectro do composto não deuterado."""
from __future__ import annotations

from dataclasses import dataclass, replace
from math import comb

import numpy as np
from scipy.linalg import solve_triangular

P13C = 0.011        # abundância de 13C (IUPAC: 0,0096–0,0116)
F_PERDA = 0.65      # fator de perda preferencial de H sobre D (Gault e Kemball, 1961), sem espectro perdeuterado


# ------------------------------------------------------------------------------------------------------- o íon
@dataclass(frozen=True)
class Ion:
    """Molécula ou fragmento tratado como molécula: nC carbonos, nH posições de H/D, faixa de m/z [mz_min, mz_max]."""
    nC: int
    nH: int
    mz_min: int
    mz_max: int
    nome: str = ""

    def __post_init__(self):
        if self.nC < 1 or self.nH < 1:
            raise ValueError("nC e nH devem ser ≥ 1")
        if self.mz_min >= self.mz_max:
            raise ValueError("mz_min deve ser menor que mz_max")
        if self.mz_min > self.MMH:
            raise ValueError(f"mz_min ({self.mz_min}) acima do íon do d0 ({self.MMH})")
        if self.mz_max < self.MMD:
            raise ValueError(f"mz_max ({self.mz_max}) abaixo do íon do d{self.nH} ({self.MMD})")

    @property
    def MMH(self) -> int:
        """m/z do íon não deuterado (12C), M_H."""
        return 12 * self.nC + self.nH

    @property
    def MMD(self) -> int:
        """m/z do íon perdeuterado, M_D."""
        return 12 * self.nC + 2 * self.nH

    @property
    def nP(self) -> int:
        return self.mz_max - self.mz_min + 1

    @property
    def mz(self) -> np.ndarray:
        return np.arange(self.mz_min, self.mz_max + 1)

    def avisos(self) -> list[str]:
        """Avisos sobre a faixa de m/z escolhida."""
        a = []
        if self.nP <= self.nH + 1:
            a.append("sistema sem graus de liberdade: o número de m/z deve ser maior que nH + 1")
        if self.mz_min <= max(self.MMD - 18, self.MMH - 15):
            a.append("a faixa pode incluir o espectro de M − 15 (moléculas com metila)")
        if not (self.mz_min <= self.MMH - 3 and self.mz_max >= self.MMD + 2):
            a.append("faixa recomendada: pelo menos de MMH − 3 a MMD + 2")
        if self.mz_min < self.MMH - self.nH:
            a.append("a faixa começa abaixo de MMH − nH (inclui íons com menos carbonos)")
        if self.mz_min > self.MMH - self.nH:
            a.append(f"a faixa começa acima de MMH − nH = {self.MMH - self.nH}: perdas de mais de "
                     f"{self.MMH - self.mz_min} átomos do d0 ficam fora da faixa e não entram na matriz")
        return a


# --------------------------------------------------------------------------------------------------------- 13C
def matriz_c13(nC: int, p: float = P13C, exata: bool = False) -> np.ndarray:
    """Probabilidade P_k de k átomos de 13C num íon com nC carbonos.
    Padrão (primeira ordem): [1 − Σ, C(n,1)·p, C(n,2)·p², …], sem o fator (1 − p)^(n − k). Exata: binomial."""
    if exata:
        return np.array([comb(nC, k) * p ** k * (1 - p) ** (nC - k) for k in range(nC + 1)])
    m = [comb(nC, k) * p ** k for k in range(1, nC + 1)]
    return np.array([1.0 - sum(m)] + m)


def corrige_c13(espectro, ion: Ion, p: float = P13C, exata: bool = False) -> np.ndarray:
    """Espectro só com 12C.
    Padrão: percorre as massas de mz_min a MMD em ordem crescente, divide pela fração sem 13C e retira a contribuição
    do 13C das massas seguintes (sistema triangular resolvido por substituição). Exata: resolve o sistema triangular
    y = C·t com a binomial exata em toda a faixa."""
    y = np.asarray(espectro, float)
    c = matriz_c13(ion.nC, p, exata)
    if exata:
        n = len(y)
        C = np.zeros((n, n))
        for k, ck in enumerate(c):
            idx = np.arange(k, n)
            C[idx, idx - k] = ck
        return solve_triangular(C, y, lower=True)
    a = y.copy()
    for i in range(ion.MMD - ion.mz_min + 1):
        a[i] = a[i] / c[0]
        for j in range(1, len(c)):
            if i + j >= len(a):
                break
            a[i + j] = a[i + j] - c[j] * a[i]
    return a


# ------------------------------------------------------------------------------------------ fatores de perda de D
def fatores_perda(ion: Ion, f: float = F_PERDA, forma: str = "constante", ph=None, pd=None) -> np.ndarray:
    """Fator f_d que multiplica a intensidade de um íon formado com perda de d átomos de D (f_0 = 1).
    forma "constante": f_d = f para todo d ≥ 1; "potencia": f_d = f^d; "perdeuterado": f_d = I_D(MMD − 2d)/I_H(MMH − d),
    com os espectros do composto não deuterado (ph) e do perdeuterado (pd) já sem 13C, cada um dividido pelo seu
    íon molecular."""
    n = (ion.MMD - ion.mz_min) // 2
    if forma == "constante":
        return np.array([1.0] + [f] * n)
    if forma == "potencia":
        return np.array([f ** d for d in range(n + 1)])
    if forma == "perdeuterado":
        ph = np.asarray(ph, float)
        pd = np.asarray(pd, float)
        ph = ph / ph[ion.MMH - ion.mz_min]
        pd = pd / pd[ion.MMD - ion.mz_min]
        out = [1.0]
        for d in range(1, n + 1):
            jh = ion.MMH - d - ion.mz_min
            out.append(pd[ion.MMD - 2 * d - ion.mz_min] / ph[jh] if jh >= 0 and ph[jh] > 0 else np.nan)
        return np.array(out)
    raise ValueError(f"forma desconhecida: {forma}")


# ---------------------------------------------------------------------------------------- matriz de espectros
def matriz_espectros(ph, ion: Ion, fat, normalizacao: str = "mplus") -> np.ndarray:
    """Coluna n = espectro do isotopólogo d_n (m/z mz_min..mz_max) previsto do espectro do d0 (ph, já sem 13C).

    O íon que perde h átomos de H e d de D do d_n (massa m_n = MMH + n) cai em m_n − h − 2d e recebe
        f_d · C(nH − n, h)·C(n, d)/C(nH, h + d) · I_0(MMH − h − d),
    a intensidade do íon do d0 que perdeu h + d átomos, repartida pela probabilidade hipergeométrica de que h deles
    sejam H e d sejam D, vezes o fator de perda de D. As massas acima de m_n copiam as do d0 acima de MMH. Perdas cujo
    íon do d0 cai abaixo de mz_min (fora da faixa medida) não entram.
    normalizacao "mplus": colunas na escala do íon molecular do d0 (cada isotopólogo com o mesmo íon molecular por
    mol, a hipótese clássica); "soma": cada coluna com a mesma soma da coluna do d0 (mesma corrente iônica por mol)."""
    ph = np.asarray(ph, float)
    fat = np.asarray(fat, float)
    nP, nH, mz0, MMH = ion.nP, ion.nH, ion.mz_min, ion.MMH
    M = np.zeros((nP, nH + 1))
    M[:, 0] = ph
    for nD in range(1, nH + 1):
        nHm = nH - nD
        massa = MMH + nD
        for i in range(1, ion.mz_max - massa + 1):
            M[massa - mz0 + i, nD] = M[MMH - mz0 + i, 0]
        for hp in range(nHm + 1):
            for dp in range(nD + 1):
                mp = hp + 2 * dp
                if mp > massa - mz0:
                    break
                src = MMH - mz0 - hp - dp
                if src < 0:
                    continue
                A = comb(nHm, hp) * comb(nD, dp) / comb(nH, hp + dp) * fat[dp] * M[src, 0]
                M[massa - mz0 - mp, nD] += A
    if normalizacao == "soma":
        s0 = M[:, 0].sum()
        M = M * (s0 / M.sum(axis=0))[None, :]
    elif normalizacao != "mplus":
        raise ValueError(f"normalização desconhecida: {normalizacao}")
    return M


# ------------------------------------------------------------------------------------------------- configuração
@dataclass(frozen=True)
class Config:
    """Escolhas do método (o padrão é PADRAO).
    c13_exata: 13C pela binomial exata (padrão: primeira ordem); p13c: abundância de 13C; f, forma_f: fator de perda
    ("constante" ou "potencia"); normalizacao: "mplus" ou "soma"; ponderado: ajuste com pesos 1/σ² (o ajuste em série
    liga sozinho); metodo: "nnls" (padrão) ou "mq" (mínimos quadrados sem restrição)."""
    c13_exata: bool = False
    p13c: float = P13C
    f: float = F_PERDA
    forma_f: str = "constante"
    normalizacao: str = "mplus"
    ponderado: bool = False
    metodo: str = "nnls"
    nome: str = "padrao"

    def com(self, **kw) -> "Config":
        return replace(self, **kw)


PADRAO = Config()


def prepara(ph_bruto, ion: Ion, cfg: Config = PADRAO, pd_bruto=None):
    """Espectro de referência corrigido do 13C, fatores de perda e matriz de espectros."""
    ph = corrige_c13(ph_bruto, ion, cfg.p13c, cfg.c13_exata)
    if pd_bruto is not None:
        pd = corrige_c13(pd_bruto, ion, cfg.p13c, cfg.c13_exata)
        fat = fatores_perda(ion, forma="perdeuterado", ph=ph, pd=pd)
    else:
        fat = fatores_perda(ion, cfg.f, cfg.forma_f)
    M = matriz_espectros(ph, ion, fat, normalizacao=cfg.normalizacao)
    return ph, fat, M


def linhas_intacto(ion: Ion) -> np.ndarray:
    """Linha (índice em ion.mz) do íon intacto de cada isotopólogo d_n, m/z = MMH + n."""
    return ion.MMH - ion.mz_min + np.arange(ion.nH + 1)


def partes_matriz(M: np.ndarray, ion: Ion, tol: float = 1e-2):
    """Separa a matriz em íon intacto e o resto (fragmentos e as massas copiadas do d0 acima de m_n).

    Devolve (Mf, g, ativa): Mf = M sem o íon intacto de cada coluna; g = 1 nas linhas que recebem algum fragmento
    (intensidade positiva > tol do íon intacto da coluna) e 0 nas linhas que só têm o íon intacto de um isotopólogo
    (no propano, m/z 51 e 52: d7 e d8); ativa = linhas com alguma intensidade prevista (as outras não entram no
    ajuste). Valores negativos copiados do d0 (a correção do 13C sobre uma referência zerada acima do íon molecular)
    não contam como fragmento."""
    rows = linhas_intacto(ion)
    cols = np.arange(M.shape[1])
    Mf = M.copy()
    Mf[rows, cols] = 0.0
    escala = np.abs(M[rows, cols])
    escala = np.where(escala > 0, escala, np.abs(M).max())
    g = (Mf > tol * escala[None, :]).any(axis=1).astype(float)
    ativa = (np.abs(M) > tol * escala[None, :]).any(axis=1)
    return Mf, g, ativa


def espectro_sintetico(M: np.ndarray, x, total: float | None = None) -> np.ndarray:
    """Espectro (sem 13C) de uma mistura com frações x (soma 1 ou 100) na escala da matriz M."""
    x = np.asarray(x, float)
    x = x / x.sum()
    y = M @ x
    return y if total is None else y * total / y.sum()


def reaplica_c13(t, ion: Ion, p: float = P13C) -> np.ndarray:
    """Inverso exato da correção: espectro com 13C a partir do espectro só com 12C (para dados sintéticos)."""
    c = matriz_c13(ion.nC, p, exata=True)
    t = np.asarray(t, float)
    y = np.zeros_like(t)
    for k, ck in enumerate(c):
        y[k:] += ck * t[:len(t) - k]
    return y


def binomial(nH: int, p: float) -> np.ndarray:
    """Distribuição binomial (%) de nH posições com probabilidade p de D."""
    return np.array([100.0 * comb(nH, k) * p ** k * (1 - p) ** (nH - k) for k in range(nH + 1)])


__all__ = ["Ion", "Config", "PADRAO", "P13C", "F_PERDA", "matriz_c13", "corrige_c13", "fatores_perda",
           "matriz_espectros", "prepara", "linhas_intacto", "partes_matriz", "espectro_sintetico", "reaplica_c13",
           "binomial"]
