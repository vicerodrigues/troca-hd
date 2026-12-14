# troca-hd

Frações molares dos isotopólogos deuterados d0…dn de hidrocarbonetos a partir de espectros de massas de CG-EM, pelo
**ajuste em série**.

*English summary.* troca-hd computes the mole fractions of the deuterated isotopologues of a hydrocarbon (or of a
fragment ion treated as a molecule) from GC-MS spectra. The spectrum of each isotopologue is built from the spectrum of
the undeuterated compound, with ¹³C correction, statistical loss of H and D and a factor for the preferential loss of H
over D. All injections of an H–D exchange test are then fitted together (the *series fit*) by non-negative least
squares, weighted by a variance function estimated from their own residuals (measurement noise everywhere, model
error only at the m/z values that receive fragment ions), with an upper bound on the intact ion of each isotopologue.

## O método

1. Correção do ¹³C natural (primeira ordem, ou binomial exata).
2. Espectro de cada isotopólogo d_n previsto do espectro do d0, com a perda estatística (hipergeométrica) de H e D e
   o fator de perda preferencial de H sobre D (0,65 constante, f^d, ajustado aos dados ou tirado do espectro
   perdeuterado).
3. Ajuste em série: as injeções de um teste ajustadas juntas por mínimos quadrados não negativos, com pesos 1/σ²;
   σ² = ruído de medida (mínimo: o das injeções de referência repetidas) + erro do modelo nas m/z que recebem
   fragmentos, estimados dos resíduos; teto no íon intacto de cada isotopólogo.
4. Diagnósticos: R² não centrado, χ² reduzido, resíduos padronizados, teste do íon molecular.
5. Incerteza: Monte Carlo e faixas de não unicidade por programação linear; perfil do fator de perda.
6. Fragmentos tratados como moléculas e deconvolução fragmento → molécula.

## Instalação

```
pip install https://github.com/vicerodrigues/troca-hd/archive/refs/heads/master.zip
```

Requer Python ≥ 3.9, NumPy e SciPy. Para ler planilhas (.xls, .xlsx) instale também `xlrd` e `openpyxl`.

## Uso

Linha de comando, com os arquivos DATA.MS do ChemStation (o arquivo ou a pasta .D de cada injeção), a janela do pico
e a de linha de base, em minutos:

```
python -m trocahd2 --ion 3 8 36 53 --ref R1.D R2.D --mistura 01.D 02.D 03.D --janela 6.70 6.95 --linha-base 6.40 6.60 --saida resultados.xlsx
```

`--ion` recebe nC, nH, mz_min e mz_max. Outras opções: `--perdeuterado`, `--f`, `--forma`, `--c13-exata` e
`--sem-peso` (o ajuste comum, injeção a injeção, só para comparação). O programa também lê planilhas de áreas por m/z
(.xls, .xlsx, .csv) e espectros JCAMP-DX. `python -m trocahd2 --help` mostra tudo.

Como biblioteca:

```python
from trocahd2 import Ion, PADRAO, ajusta_serie, ruido_minimo

ion = Ion(3, 8, 36, 53, "C3H8")                  # nC, nH, faixa de m/z
minimo = ruido_minimo([R1, R2])                   # ruído das referências repetidas do teste
serie, variancia = ajusta_serie((R1 + R2) / 2, injecoes, ion, PADRAO, minimo)
for r in serie:
    print(r.x, r.adc, r.r2_nc, r.chi2_red_com(minimo))
```

## Verificação

```
python -m trocahd2.verificacao
```

Confere, com dados sintéticos, a correção do ¹³C, a recuperação de misturas sem ruído, o ajuste em série de um teste
com 1 % de ruído, as faixas por programação linear e a matriz hipergeométrica.

## Arquivos

| Arquivo | Conteúdo |
| --- | --- |
| `trocahd2/nucleo.py` | íon, correção do ¹³C, fatores de perda, matriz dos espectros dos isotopólogos, configuração |
| `trocahd2/ajuste.py` | ajuste de uma injeção, ajuste em série, R², χ² reduzido, φ, ADC, binomial, perfil do fator |
| `trocahd2/ruido.py` | ruído das referências repetidas e função de variância dos resíduos |
| `trocahd2/incerteza.py` | Monte Carlo e faixas de não unicidade por programação linear |
| `trocahd2/fragmentos.py` | deconvolução fragmento → molécula |
| `trocahd2/leitura.py` | DATA.MS do ChemStation, planilhas de áreas e JCAMP-DX |
| `trocahd2/__main__.py` | linha de comando |
| `trocahd2/verificacao.py` | verificação interna |

## Versões

- 2.0.1: a ajuda da linha de comando (`--help`) sai em UTF-8 também com a saída redirecionada no Windows.
- 2.0.0: o ajuste em série, os diagnósticos, a incerteza e a leitura do DATA.MS, sem interface gráfica.
- A versão 1 (programa com interface gráfica) está na branch `v1`.

## Como citar

Frações de isotopólogos deuterados de hidrocarbonetos por CG-EM: o ajuste em série e o programa troca-hd. Artigo em
preparação.

## Licença

MIT (arquivo `LICENSE`).
