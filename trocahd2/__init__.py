"""troca-hd – frações molares dos isotopólogos d0..dn de um hidrocarboneto (ou de um fragmento tratado como molécula)
a partir dos espectros de massas de CG-EM, pelo ajuste em série.

  1. correção do 13C natural;
  2. espectro de cada d_n previsto do espectro do composto não deuterado, com a perda estatística (hipergeométrica)
     de H e D e o fator de perda preferencial de H sobre D (0,65 constante, f^d, ajustado aos dados ou tirado do
     espectro perdeuterado);
  3. ajuste em série: todas as injeções de um teste por mínimos quadrados não negativos com pesos 1/σ², σ² = ruído de
     medida (mínimo: o das referências repetidas) + erro do modelo nas m/z que recebem fragmentos, estimados dos
     resíduos; teto no íon intacto de cada d_n; normalização a 100 %;
  4. diagnósticos: R² não centrado, χ² reduzido, resíduos padronizados, teste do íon molecular;
  5. incerteza por Monte Carlo e faixas de não unicidade por programação linear; perfil do fator de perda;
  6. deconvolução fragmento → molécula (hipergeométrica).
Leitura do DATA.MS do ChemStation, de planilhas de áreas e de JCAMP-DX. Uso como biblioteca ou pela linha de comando
(python -m trocahd2). Dependências: NumPy e SciPy (xlrd e openpyxl só para planilhas).
"""
from .ajuste import Resultado, ajusta, ajusta_serie, p_binomial, perfil_fator, resolve
from .fragmentos import deconvolui, fragmenta, matriz_hipergeometrica
from .incerteza import faixas, k_minimo, monte_carlo
from .leitura import le_data_ms, le_jcamp, matriz_eic, soma_pico
from .nucleo import (F_PERDA, P13C, PADRAO, Config, Ion, binomial, corrige_c13, espectro_sintetico, fatores_perda,
                     matriz_c13, matriz_espectros, prepara, reaplica_c13)
from .ruido import RUIDO_PADRAO, ModeloRuido, estima, estima_residuos, ruido_minimo, variancia_por_faixa

__version__ = "2.0.1"
