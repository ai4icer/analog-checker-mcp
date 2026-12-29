"""Deterministic checkers beyond PLL: ADC, LDO, op-amp, EM, CDAC, thermal.

Same discipline as checkers.py: units explicit in argument names, every
result carries its assumptions, behavior-level (not silicon-measured).
Formulas are textbook-standard; conventions that vary across literature
(Walden FoM denominator, noise gamma, Pelgrom coefficient) are inputs or
stated assumptions, never silently baked in.
"""
import math

_K = 1.380649e-23  # Boltzmann constant, J/K (exact SI)


def _finite(name, v):
    # bool is an int subclass and strings crash math.isfinite with
    # TypeError; both are caller bugs, report them as ValueError
    # naming the argument (MCP/CLI layers surface ValueError cleanly).
    if isinstance(v, bool) or not isinstance(v, (int, float)) \
            or not math.isfinite(v):
        raise ValueError(f"{name} must be a finite number")
    return v


def _pos(**kw):
    for k, v in kw.items():
        if _finite(k, v) <= 0:
            raise ValueError(f"{k} must be positive and finite")


def adc_fom(sndr_db, power_w, fs_hz, bw_hz=None):
    """ENOB from SNDR; Walden and Schreier FoMs.

    ENOB = (SNDR - 1.76) / 6.02.
    Walden FoM_W = P / (2^ENOB * fs)  [J/conv-step] -- fs convention stated;
    some papers use 2*ERBW instead of fs, which shifts the number.
    Schreier FoM_S = SNDR + 10*log10(BW / P)  [dB], BW defaults to fs/2.
    """
    _pos(power_w=power_w, fs_hz=fs_hz)
    _finite("sndr_db", sndr_db)
    bw = bw_hz if bw_hz is not None else fs_hz / 2
    _pos(bw_hz=bw)
    enob = (sndr_db - 1.76) / 6.02
    walden = power_w / (2 ** enob * fs_hz)
    schreier = sndr_db + 10 * math.log10(bw / power_w)
    return {"enob_bits": enob, "walden_fom_j_per_conv": walden,
            "walden_fom_fj_per_conv": walden * 1e15,
            "schreier_fom_db": schreier, "bw_hz": bw,
            "assumptions": ["ENOB=(SNDR-1.76)/6.02",
                            "Walden=P/(2^ENOB*fs); 2*ERBW convention differs",
                            "Schreier=SNDR+10log10(BW/P), BW=fs/2 unless given",
                            "behavior-level, not silicon-measured"]}


def ldo_check(vin_v, vout_v, iload_a, iq_a, psrr_db=None, psrr_req_db=None):
    """Dropout headroom, current efficiency, optional PSRR margin."""
    _pos(vin_v=vin_v, vout_v=vout_v, iload_a=iload_a)
    if _finite("iq_a", iq_a) < 0:
        raise ValueError("iq_a must be finite and >= 0")
    if vout_v >= vin_v:
        raise ValueError("vout_v must be below vin_v for an LDO")
    eff = vout_v * iload_a / (vin_v * (iload_a + iq_a))
    out = {"dropout_v": vin_v - vout_v, "efficiency": eff,
           "power_diss_w": (vin_v - vout_v) * iload_a + vin_v * iq_a,
           "assumptions": ["efficiency=Vout*Iload/(Vin*(Iload+Iq))",
                           "PSRR is frequency-dependent; state the frequency"]}
    if psrr_db is not None and psrr_req_db is not None:
        # NaN here used to yield margin=nan and a silent "fail" verdict
        # indistinguishable from a real PSRR shortfall.
        margin = _finite("psrr_db", psrr_db) - _finite("psrr_req_db", psrr_req_db)
        out["psrr_margin_db"] = margin
        out["verdict"] = "pass" if margin >= 0 else "fail"
    return out


def opamp_check(gm_s, cc_f, itail_a, gamma=2.0 / 3.0, temp_k=300.0):
    """Two-stage Miller op-amp first-order estimates from gm, Cc, Itail.

    GBW = gm / (2*pi*Cc);  SR = Itail / Cc;
    input-referred thermal noise density en = sqrt(8*k*T*gamma/(3*gm))
    (differential pair only; load/current-mirror noise not included).
    """
    _pos(gm_s=gm_s, cc_f=cc_f, itail_a=itail_a, gamma=gamma, temp_k=temp_k)
    gbw = gm_s / (2 * math.pi * cc_f)
    en = math.sqrt(8 * _K * temp_k * gamma / (3 * gm_s))
    return {"gbw_hz": gbw, "slew_rate_v_per_s": itail_a / cc_f,
            "slew_rate_v_per_us": itail_a / cc_f / 1e6,
            "en_v_per_sqrt_hz": en, "en_nv_per_sqrt_hz": en * 1e9,
            "assumptions": ["GBW=gm/(2*pi*Cc), SR=Itail/Cc (Miller two-stage)",
                            "en=sqrt(8kT*gamma/(3gm)), input pair only",
                            f"gamma={gamma:.3f}, T={temp_k} K",
                            "behavior-level, not silicon-measured"]}


def em_check(current_a, width_um, thickness_um, jmax_a_per_um2,
             ivia_max_a=None, temp_c=None, jmax_temp_c=None):
    """Metal current density vs limit; via count if per-via limit given.

    J = I / (W * t). jmax must come from the target PDK DRM at the stated
    temperature -- this checker does not invent foundry limits.
    """
    _pos(current_a=current_a, width_um=width_um, thickness_um=thickness_um,
         jmax_a_per_um2=jmax_a_per_um2)
    j = current_a / (width_um * thickness_um)
    out = {"j_a_per_um2": j, "jmax_a_per_um2": jmax_a_per_um2,
           "margin_ratio": jmax_a_per_um2 / j,
           "verdict": "pass" if j <= jmax_a_per_um2 else "fail",
           "assumptions": ["J=I/(W*t); jmax from target PDK DRM",
                           "state temperature and DC vs RMS/peak with jmax"]}
    if ivia_max_a is not None:
        _pos(ivia_max_a=ivia_max_a)
        out["vias_required"] = math.ceil(current_a / ivia_max_a)
    if temp_c is not None and jmax_temp_c is not None \
            and _finite("temp_c", temp_c) > _finite("jmax_temp_c", jmax_temp_c):
        out["warning"] = (f"operating {temp_c} C exceeds jmax rating "
                          f"{jmax_temp_c} C; derate jmax per DRM before trusting verdict")
    return out


def cdac_mismatch(n_bits, unit_area_um2, pelgrom_ac_pct_um):
    """CDAC unit-capacitor mismatch (Pelgrom) and MSB-transition DNL sigma.

    sigma(DeltaC/C) = A_C / sqrt(unit area), A_C in %*um (process input).
    Worst DNL (MSB transition) sigma ~ sqrt(2^N) * sigma_unit in LSB,
    first-order, uncorrelated unit caps assumed.
    """
    if not isinstance(n_bits, int) or isinstance(n_bits, bool) or n_bits < 1:
        raise ValueError("n_bits must be a positive integer")
    _pos(unit_area_um2=unit_area_um2, pelgrom_ac_pct_um=pelgrom_ac_pct_um)
    sigma_unit = pelgrom_ac_pct_um / 100.0 / math.sqrt(unit_area_um2)
    sigma_dnl = math.sqrt(2 ** n_bits) * sigma_unit
    return {"sigma_unit_frac": sigma_unit, "sigma_unit_pct": sigma_unit * 100,
            "sigma_dnl_msb_lsb": sigma_dnl,
            "yield_3sigma_dnl_lsb": 3 * sigma_dnl,
            "assumptions": ["Pelgrom sigma=A_C/sqrt(area), A_C is a process input",
                            "sigma_DNL(MSB)~sqrt(2^N)*sigma_unit, uncorrelated units",
                            "gradient/systematic mismatch not included"]}


def thermal_check(power_w, theta_ja_c_per_w, tamb_c=25.0, tj_max_c=None):
    """Junction temperature Tj = Ta + P * theta_JA, optional limit verdict."""
    _pos(power_w=power_w, theta_ja_c_per_w=theta_ja_c_per_w)
    _finite("tamb_c", tamb_c)
    tj = tamb_c + power_w * theta_ja_c_per_w
    out = {"tj_c": tj, "rise_c": power_w * theta_ja_c_per_w,
           "assumptions": ["Tj=Ta+P*theta_JA; theta_JA is package/board dependent",
                           "hotspot above average Tj not included"]}
    if tj_max_c is not None:
        out["margin_c"] = _finite("tj_max_c", tj_max_c) - tj
        out["verdict"] = "pass" if tj <= tj_max_c else "fail"
    return out
