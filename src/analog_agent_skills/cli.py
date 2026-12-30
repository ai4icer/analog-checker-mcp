"""CLI for analog-checker-mcp checkers (JSON out, exit 2 on bad input)."""
import argparse, csv, json, os, sys
from . import __version__
from .checkers import pn_to_jitter, spur_mask_check, adpll_fom
from .domains import adc_fom, ldo_check, opamp_check, em_check, cdac_mismatch, thermal_check

def _read_csv(path):
    """Two-column numeric CSV; '#' comments and one text header row are skipped."""
    rows = []
    with open(path, newline="") as fh:
        for lineno, r in enumerate(csv.reader(fh), 1):
            cells = [c.strip() for c in r]
            while cells and cells[-1] == "":
                cells.pop()  # tolerate a trailing comma
            if not cells or cells[0].startswith("#"):
                continue
            if len(cells) != 2:
                raise ValueError(
                    f"{path}:{lineno}: expected exactly two columns, got {len(cells)}")
            try:
                rows.append((float(cells[0]), float(cells[1])))
            except ValueError:
                # Header only when NEITHER cell is numeric; a half-numeric
                # first row is bad data, not a header to silently drop.
                def _numeric(c):
                    try:
                        float(c); return True
                    except ValueError:
                        return False
                if not rows and not any(_numeric(c) for c in cells) \
                        and any(c.isalpha() for c in ",".join(cells)):
                    continue
                raise ValueError(f"{path}:{lineno}: expected two numeric columns")
    if not rows:
        raise ValueError(f"{path}: no data rows")
    return rows

def main(argv=None):
    prog = os.path.basename(sys.argv[0]) if (argv is None and sys.argv and sys.argv[0]) else "analog-checker"
    p = argparse.ArgumentParser(prog=prog)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    s = p.add_subparsers(dest="cmd", required=True)
    a = s.add_parser("pn2jitter", help="phase-noise CSV -> RMS jitter")
    a.add_argument("--csv", required=True); a.add_argument("--f-lo", type=float, default=1e4)
    a.add_argument("--f-hi", type=float, default=1e7); a.add_argument("--carrier", type=float, required=True)
    b = s.add_parser("spur-mask", help="spur CSV vs mask (dBc)")
    b.add_argument("--csv", required=True); b.add_argument("--mask-dbc", type=float, default=-50)
    c = s.add_parser("fom", help="jitter-power FoM")
    c.add_argument("--jitter-fs", type=float, required=True); c.add_argument("--power-mw", type=float, required=True)
    c.add_argument("--ref-hz", type=float, default=None, help="reference tier, recorded with the result")
    d = s.add_parser("adc-fom", help="SNDR -> ENOB, Walden/Schreier FoM")
    d.add_argument("--sndr-db", type=float, required=True); d.add_argument("--power-mw", type=float, required=True)
    d.add_argument("--fs-hz", type=float, required=True); d.add_argument("--bw-hz", type=float, default=None)
    e = s.add_parser("ldo", help="LDO dropout/efficiency/PSRR margin")
    e.add_argument("--vin", type=float, required=True); e.add_argument("--vout", type=float, required=True)
    e.add_argument("--iload-ma", type=float, required=True); e.add_argument("--iq-ua", type=float, default=0)
    e.add_argument("--psrr-db", type=float, default=None); e.add_argument("--psrr-req-db", type=float, default=None)
    f = s.add_parser("opamp", help="Miller op-amp GBW/SR/noise from gm, Cc, Itail")
    f.add_argument("--gm-ms", type=float, required=True); f.add_argument("--cc-pf", type=float, required=True)
    f.add_argument("--itail-ua", type=float, required=True)
    g = s.add_parser("em", help="metal current density vs PDK jmax")
    g.add_argument("--current-ma", type=float, required=True); g.add_argument("--width-um", type=float, required=True)
    g.add_argument("--thickness-um", type=float, required=True); g.add_argument("--jmax", type=float, required=True)
    g.add_argument("--ivia-max-ma", type=float, default=None)
    h = s.add_parser("cdac", help="CDAC Pelgrom mismatch / DNL sigma")
    h.add_argument("--bits", type=int, required=True); h.add_argument("--unit-area-um2", type=float, required=True)
    h.add_argument("--pelgrom-ac", type=float, required=True, help="A_C in %*um, process input")
    i = s.add_parser("thermal", help="Tj = Ta + P*theta_JA")
    i.add_argument("--power-w", type=float, required=True); i.add_argument("--theta-ja", type=float, required=True)
    i.add_argument("--tamb", type=float, default=25); i.add_argument("--tj-max", type=float, default=None)
    args = p.parse_args(argv)
    try:
        if args.cmd == "pn2jitter":
            out = pn_to_jitter(_read_csv(args.csv), args.f_lo, args.f_hi, args.carrier)
        elif args.cmd == "spur-mask":
            out = spur_mask_check(_read_csv(args.csv), args.mask_dbc)
        elif args.cmd == "fom":
            out = adpll_fom(args.jitter_fs * 1e-15, args.power_mw * 1e-3, ref_hz=args.ref_hz)
        elif args.cmd == "adc-fom":
            out = adc_fom(args.sndr_db, args.power_mw * 1e-3, args.fs_hz, bw_hz=args.bw_hz)
        elif args.cmd == "ldo":
            out = ldo_check(args.vin, args.vout, args.iload_ma * 1e-3, args.iq_ua * 1e-6,
                            psrr_db=args.psrr_db, psrr_req_db=args.psrr_req_db)
        elif args.cmd == "opamp":
            out = opamp_check(args.gm_ms * 1e-3, args.cc_pf * 1e-12, args.itail_ua * 1e-6)
        elif args.cmd == "em":
            out = em_check(args.current_ma * 1e-3, args.width_um, args.thickness_um, args.jmax,
                           ivia_max_a=args.ivia_max_ma * 1e-3 if args.ivia_max_ma else None)
        elif args.cmd == "cdac":
            out = cdac_mismatch(args.bits, args.unit_area_um2, args.pelgrom_ac)
        else:
            out = thermal_check(args.power_w, args.theta_ja, tamb_c=args.tamb, tj_max_c=args.tj_max)
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr); return 2
    print(json.dumps(out, indent=2)); return 0

if __name__ == "__main__":
    sys.exit(main())
