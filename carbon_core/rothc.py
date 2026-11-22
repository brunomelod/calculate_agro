"""
RothC-26.3 simplificado, vetorizado (numpy).

Modelo de Rothamsted (Coleman & Jenkinson, 1996), passo mensal, camada 0-30 cm.
Compartimentos ativos: DPM (material vegetal decomponível), RPM (resistente),
BIO (biomassa microbiana) e HUM (matéria orgânica humificada). IOM (inerte)
é fixo e estimado pela equação de Falloon et al. (1998).

Todas as funções aceitam escalares ou arrays com uma dimensão de "amostras"
(N), o que permite rodar Monte Carlo inteiro sem laço em Python por amostra.

Inicialização: assume-se que a distribuição entre compartimentos é a de
equilíbrio sob o clima e o manejo atuais, escalada para reproduzir o estoque
de carbono observado (SoilGrids / MapBiomas Solo / análise de laboratório).
A partir daí o modelo roda para frente com as entradas atuais; se elas forem
insuficientes para manter o estoque, o ΔSOC fica negativo.
"""
from typing import Dict, Optional, Sequence

import numpy as np

# Taxas anuais de decomposição (ano^-1)
K_DPM = 10.0
K_RPM = 0.3
K_BIO = 0.66
K_HUM = 0.02
K = np.array([K_DPM, K_RPM, K_BIO, K_HUM])

DEFAULT_DEPTH_CM = 30.0
# Arroz inundado: decomposição reduzida nos meses alagados (Shirato & Yokozawa, 2005)
FLOODED_RATE_MODIFIER = 0.2


# ----------------------------------------------------------------------------
# Modificadores de taxa
# ----------------------------------------------------------------------------

def temperature_modifier(temp_c):
    """Fator 'a' do RothC. temp_c em °C (média mensal)."""
    temp_c = np.asarray(temp_c, dtype=float)
    a = 47.91 / (1.0 + np.exp(106.06 / (temp_c + 18.27)))
    return np.where(temp_c < -5.0, 0.0, a)


def moisture_modifier(precip_mm, pet_mm, clay_pct, depth_cm=DEFAULT_DEPTH_CM, n_spinup_years=2):
    """
    Fator 'b' do RothC via déficit hídrico acumulado do solo (TSMD).

    precip_mm, pet_mm: arrays (..., 12) com valores mensais.
    clay_pct: argila em % (escalar ou array (N,)).
    Retorna array (..., 12).

    O RothC original usa evaporação de tanque classe A; aqui usamos
    PET (evapotranspiração de referência, TerraClimate) * 0.75, como na
    formulação original para evaporação de tanque aberto.
    """
    precip_mm = np.asarray(precip_mm, dtype=float)
    pet_mm = np.asarray(pet_mm, dtype=float)
    clay_pct = np.asarray(clay_pct, dtype=float)

    max_tsmd = -(20.0 + 1.3 * clay_pct - 0.01 * clay_pct ** 2) * (depth_cm / 23.0)
    mt = np.asarray(max_tsmd)[..., None]                     # (…, 1)

    balance = precip_mm - 0.75 * pet_mm                      # (…, 12)
    batch = np.broadcast_shapes(balance.shape[:-1], mt.shape[:-1])
    balance = np.broadcast_to(balance, batch + (12,))
    mt = np.broadcast_to(mt, batch + (1,))

    acc = np.zeros(batch)
    acc_by_month = np.zeros(batch + (12,))
    # Roda alguns anos para que o déficit acumulado chegue ao regime periódico
    for _ in range(n_spinup_years):
        for m in range(12):
            acc = np.minimum(0.0, np.maximum(acc + balance[..., m], mt[..., 0]))
            acc_by_month[..., m] = acc

    threshold = 0.444 * mt
    b = np.where(
        acc_by_month >= threshold,
        1.0,
        0.2 + 0.8 * (mt - acc_by_month) / (mt - threshold)
    )
    return np.clip(b, 0.2, 1.0)


def clay_partition(clay_pct):
    """
    Fração de cada decomposição que vira BIO e HUM (o resto sai como CO2).
    x = 1.67 * (1.85 + 1.60 * exp(-0.0786 * argila%))
    """
    clay_pct = np.asarray(clay_pct, dtype=float)
    x = 1.67 * (1.85 + 1.60 * np.exp(-0.0786 * clay_pct))
    f_bio = 0.46 / (x + 1.0)
    f_hum = 0.54 / (x + 1.0)
    return f_bio, f_hum


def inert_organic_matter(total_soc):
    """IOM (tC/ha) - Falloon et al. (1998)."""
    return 0.049 * np.asarray(total_soc, dtype=float) ** 1.139


# ----------------------------------------------------------------------------
# Dinâmica
# ----------------------------------------------------------------------------

def _monthly_matrices(rate_mod, f_bio, f_hum):
    """
    Constrói as matrizes de transição mensais M (…, 12, 4, 4) para P' = M (P + u).
    rate_mod: (…, 12) produto a*b*c*fator_manejo.
    """
    rate_mod = np.asarray(rate_mod, dtype=float)
    f_bio = np.asarray(f_bio, dtype=float)
    f_hum = np.asarray(f_hum, dtype=float)
    batch = np.broadcast_shapes(rate_mod.shape[:-1], f_bio.shape)
    rate_mod = np.broadcast_to(rate_mod, batch + (12,))

    e = np.exp(-K * rate_mod[..., None] / 12.0)      # (…, 12, 4) fração que permanece
    d = 1.0 - e                                        # fração decomposta
    M = np.zeros(batch + (12, 4, 4))
    idx = np.arange(4)
    M[..., idx, idx] = e
    # decomposição de qualquer compartimento alimenta BIO (2) e HUM (3)
    M[..., 2, :] += f_bio[..., None, None] * d
    M[..., 3, :] += f_hum[..., None, None] * d
    return M


def _input_vector(monthly_input, dpm_rpm_ratio):
    """Divide a entrada mensal (…, 12) entre DPM e RPM -> (…, 12, 4)."""
    monthly_input = np.asarray(monthly_input, dtype=float)
    ratio = np.asarray(dpm_rpm_ratio, dtype=float)
    frac_dpm = ratio / (1.0 + ratio)
    frac_dpm = frac_dpm[..., None] if frac_dpm.ndim else frac_dpm
    u = np.zeros(monthly_input.shape + (4,))
    u[..., 0] = monthly_input * frac_dpm
    u[..., 1] = monthly_input * (1.0 - frac_dpm)
    return u


def annual_map(M, u):
    """
    Compõe 12 meses em um mapa afim anual: P_{ano+1} = A P + b.
    M: (…, 12, 4, 4); u: (…, 12, 4).
    """
    batch = M.shape[:-3]
    A = np.broadcast_to(np.eye(4), batch + (4, 4)).copy()
    b = np.zeros(batch + (4,))
    for m in range(12):
        Mm = M[..., m, :, :]
        A = Mm @ A
        b = np.einsum('...ij,...j->...i', Mm, b + u[..., m, :])
    return A, b


def equilibrium_pools(A, b):
    """Estado periódico de equilíbrio: P* = (I - A)^-1 b."""
    I = np.broadcast_to(np.eye(4), A.shape)
    return np.linalg.solve(I - A, b[..., None])[..., 0]


def soil_cover_vector(months_covered: float):
    """Fator 'c' mensal: 0.6 com cobertura vegetal, 1.0 solo descoberto."""
    months_covered = int(round(max(0, min(12, months_covered))))
    c = np.ones(12)
    c[:months_covered] = 0.6
    return c


def _rate_modifier(temp_monthly, precip_monthly, pet_monthly, clay_pct, depth_cm, cover, rate_factor, flooded=None):
    """a * b * c * fator (…, 12); nos meses alagados, b é substituído por 0,2."""
    a = temperature_modifier(temp_monthly)
    b = moisture_modifier(precip_monthly, pet_monthly, clay_pct, depth_cm)
    if flooded is not None:
        b = np.where(np.asarray(flooded, dtype=bool), FLOODED_RATE_MODIFIER, b)
    rf = np.asarray(rate_factor, dtype=float)
    rf = rf[..., None] if rf.ndim else rf
    return a * b * np.asarray(cover, dtype=float) * rf


def _monthly_input(annual_input_tc):
    x = np.asarray(annual_input_tc, dtype=float)
    return (x[..., None] if x.ndim else x) * np.ones(12) / 12.0


def _run_history(clay_pct, temp_monthly, precip_monthly, pet_monthly, phases, depth_cm, past_scale, current_scale):
    """Roda as fases; entradas das fases passadas × past_scale e da fase atual × current_scale."""
    clay_pct = np.asarray(clay_pct, dtype=float)
    f_bio, f_hum = clay_partition(clay_pct)
    pools = None
    last = len(phases) - 1
    for i, ph in enumerate(phases):
        scale = current_scale if i == last else past_scale
        rate = _rate_modifier(temp_monthly, precip_monthly, pet_monthly, clay_pct, depth_cm,
                              ph["cover"], ph["rate_factor"], ph.get("flooded"))
        inp = np.asarray(ph["input"], dtype=float) * scale
        A, b = annual_map(_monthly_matrices(rate, f_bio, f_hum), _input_vector(_monthly_input(inp), ph["dpm_rpm"]))
        if pools is None:
            pools = equilibrium_pools(A, b)
            continue
        for _ in range(int(ph["years"])):
            pools = np.einsum('...ij,...j->...i', A, pools) + b
    return pools


def history_pools(soc_stock, clay_pct, temp_monthly, precip_monthly, pet_monthly, phases,
                  depth_cm=DEFAULT_DEPTH_CM):
    """
    Compartimentos ativos atuais (…, 4), em tC/ha, coerentes com o histórico de
    uso da terra E com o estoque medido.

    phases: lista de dicts {years, input, dpm_rpm, cover, rate_factor, flooded?}
    em ordem cronológica; a 1ª fase define o equilíbrio inicial (ex.: vegetação
    nativa) e a última é o manejo atual.

    O RothC é linear nas entradas: pools = s·P_passado + P_atual, onde P_atual
    vem das entradas do manejo atual (conhecidas) e P_passado das fases
    anteriores (entradas típicas, de nível incerto). Escolhe-se s para que o
    estoque total bata com o medido. Assim, uma área aberta há 2 anos ainda
    carrega o excesso de C da vegetação e perde mais rápido que uma aberta há
    25 anos — o que reescalar só a forma não captura.
    Se o estoque medido for menor do que o manejo atual sozinho explicaria
    (s <= 0), cai para a forma do histórico reescalada.
    """
    soc_stock = np.asarray(soc_stock, dtype=float)
    active_target = np.maximum(soc_stock - inert_organic_matter(soc_stock), 0.0)
    p_past = _run_history(clay_pct, temp_monthly, precip_monthly, pet_monthly, phases, depth_cm, 1.0, 0.0)
    p_cur = _run_history(clay_pct, temp_monthly, precip_monthly, pet_monthly, phases, depth_cm, 0.0, 1.0)
    s = (active_target - p_cur.sum(-1)) / np.maximum(p_past.sum(-1), 1e-9)
    ok = s > 0.05
    pools = np.where(ok[..., None], np.maximum(s, 0.05)[..., None] * p_past + p_cur, 0.0)
    shape = p_past + p_cur
    scaled = shape * (active_target / np.maximum(shape.sum(-1), 1e-9))[..., None]
    return np.where(ok[..., None], pools, scaled)


def history_shape(clay_pct, temp_monthly, precip_monthly, pet_monthly, phases, depth_cm=DEFAULT_DEPTH_CM):
    """Forma (não normalizada) dos compartimentos após o histórico, com as entradas típicas."""
    return _run_history(clay_pct, temp_monthly, precip_monthly, pet_monthly, phases, depth_cm, 1.0, 1.0)


def simulate(
    soc_stock,
    clay_pct,
    temp_monthly,
    precip_monthly,
    pet_monthly,
    annual_input_tc,
    *,
    dpm_rpm_ratio=1.44,
    cover_monthly: Optional[Sequence[float]] = None,
    rate_factor=1.0,
    init_annual_input_tc=None,
    init_rate_factor=None,
    init_cover_monthly: Optional[Sequence[float]] = None,
    init_shape=None,
    flooded: Optional[Sequence[bool]] = None,
    init_flooded: Optional[Sequence[bool]] = None,
    years: int = 1,
    depth_cm: float = DEFAULT_DEPTH_CM,
) -> Dict[str, np.ndarray]:
    """
    Roda o RothC a partir do estoque observado.

    Parâmetros podem ser escalares ou arrays (N,) — clima mensal (12,) ou (N, 12).

    - soc_stock: estoque de C orgânico total observado (tC/ha, 0-30 cm)
    - annual_input_tc: entrada anual de C (resíduo + raiz + aportes), tC/ha/ano
    - rate_factor: multiplicador das taxas de decomposição (efeito do preparo do solo)
    - init_rate_factor / init_cover_monthly: manejo usado para definir a
      distribuição inicial dos compartimentos (padrão: o mesmo da simulação)
    - init_shape: distribuição inicial explícita (…, 4), ex. de history_shape();
      tem prioridade sobre o equilíbrio
    - flooded: 12 booleanos com os meses alagados (arroz irrigado)

    Retorna dict com trajetória anual de SOC total (…, years+1), respiração
    e entradas do 1º ano.
    """
    soc_stock = np.asarray(soc_stock, dtype=float)
    clay_pct = np.asarray(clay_pct, dtype=float)
    cover = np.asarray(cover_monthly if cover_monthly is not None else np.full(12, 0.6), dtype=float)
    f_bio, f_hum = clay_partition(clay_pct)
    cover0 = np.asarray(init_cover_monthly, dtype=float) if init_cover_monthly is not None else cover

    def rate(rf, cov, fl):
        return _rate_modifier(temp_monthly, precip_monthly, pet_monthly, clay_pct, depth_cm, cov, rf, fl)

    monthly_input = _monthly_input(annual_input_tc)

    if init_shape is not None:
        eq = np.asarray(init_shape, dtype=float)
    else:
        # Distribuição inicial: equilíbrio sob o manejo de referência, escalado ao estoque observado
        rf0 = rate_factor if init_rate_factor is None else init_rate_factor
        in0 = annual_input_tc if init_annual_input_tc is None else init_annual_input_tc
        fl0 = flooded if init_flooded is None else init_flooded
        shape_input = _monthly_input(np.maximum(np.asarray(in0, dtype=float), 1e-6))
        A0, b0 = annual_map(_monthly_matrices(rate(rf0, cover0, fl0), f_bio, f_hum),
                            _input_vector(shape_input, dpm_rpm_ratio))
        eq = equilibrium_pools(A0, b0)
    iom = inert_organic_matter(soc_stock)
    active_target = np.maximum(soc_stock - iom, 0.0)
    pools = eq * (active_target / np.maximum(eq.sum(-1), 1e-9))[..., None]

    # Simulação para frente
    A, bb = annual_map(_monthly_matrices(rate(rate_factor, cover, flooded), f_bio, f_hum),
                       _input_vector(monthly_input, dpm_rpm_ratio))
    traj = [pools.sum(-1) + iom]
    p = pools
    for _ in range(years):
        p = np.einsum('...ij,...j->...i', A, p) + bb
        traj.append(p.sum(-1) + iom)
    traj = np.stack(traj, axis=-1)

    first_year_input = np.asarray(annual_input_tc, dtype=float)
    delta_first = traj[..., 1] - traj[..., 0]
    respiration_first = first_year_input - delta_first

    return {
        "soc_trajectory": traj,
        "delta_soc_first_year": delta_first,
        "respiration_first_year": respiration_first,
        "iom": iom,
        "initial_pools": pools,
        "rate_modifier_mean": np.mean(temperature_modifier(temp_monthly) * moisture_modifier(
            precip_monthly, pet_monthly, clay_pct, depth_cm) * cover, axis=-1),
    }
