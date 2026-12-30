"""Zero-dependency MCP server (JSON-RPC 2.0 over stdio, newline-delimited).

Implements initialize / ping / tools/list / tools/call for all
checkers (PLL + ADC/LDO/op-amp/EM/CDAC/thermal), so any MCP client can call them without extra packages:
    analog-checker-mcp  # or alias: aask-mcp / python -m analog_agent_skills.mcp_server
Results are behavior-level, not silicon-measured; jitter always carries
its integration band.
"""
import argparse, json, os, sys
from . import __version__
from .checkers import pn_to_jitter, spur_mask_check, adpll_fom
from .domains import adc_fom, ldo_check, opamp_check, em_check, cdac_mismatch, thermal_check

TOOLS = [
    {"name": "pn_to_jitter",
     "description": "Integrate SSB phase noise L(f) [dBc/Hz] to RMS jitter; band always stated.",
     "inputSchema": {"type": "object", "required": ["points", "f_lo", "f_hi", "carrier_hz"],
        "properties": {"points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                                  "description": "[[offset_hz, dbc_per_hz], ...]"},
                       "f_lo": {"type": "number"}, "f_hi": {"type": "number"}, "carrier_hz": {"type": "number"}}}},
    {"name": "spur_mask_check",
     "description": "Check spur table [[offset_hz, dbc], ...] against a dBc mask; returns margins + verdict.",
     "inputSchema": {"type": "object", "required": ["spurs", "mask_dbc"],
        "properties": {"spurs": {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}},
                       "mask_dbc": {"type": "number"}}}},
    {"name": "adpll_fom",
     "description": "Jitter-power FoM = 10log10(jitter^2 * P/1mW); state band & ref tier with jitter.",
     "inputSchema": {"type": "object", "required": ["rms_jitter_s", "power_w"],
        "properties": {"rms_jitter_s": {"type": "number"}, "power_w": {"type": "number"},
                       "ref_hz": {"type": ["number", "null"]}}}},
    {"name": "adc_fom", "description": "ENOB from SNDR; Walden (fs convention) and Schreier FoMs.",
     "inputSchema": {"type": "object", "required": ["sndr_db", "power_w", "fs_hz"],
        "properties": {"sndr_db": {"type": "number"}, "power_w": {"type": "number"},
                       "fs_hz": {"type": "number"}, "bw_hz": {"type": ["number", "null"]}}}},
    {"name": "ldo_check", "description": "LDO dropout, efficiency, dissipation, optional PSRR margin.",
     "inputSchema": {"type": "object", "required": ["vin_v", "vout_v", "iload_a", "iq_a"],
        "properties": {"vin_v": {"type": "number"}, "vout_v": {"type": "number"},
                       "iload_a": {"type": "number"}, "iq_a": {"type": "number"},
                       "psrr_db": {"type": ["number", "null"]}, "psrr_req_db": {"type": ["number", "null"]}}}},
    {"name": "opamp_check", "description": "Miller op-amp GBW/SR/input noise from gm, Cc, Itail.",
     "inputSchema": {"type": "object", "required": ["gm_s", "cc_f", "itail_a"],
        "properties": {"gm_s": {"type": "number"}, "cc_f": {"type": "number"}, "itail_a": {"type": "number"}}}},
    {"name": "em_check", "description": "Metal current density vs PDK jmax; via count if per-via limit given.",
     "inputSchema": {"type": "object", "required": ["current_a", "width_um", "thickness_um", "jmax_a_per_um2"],
        "properties": {"current_a": {"type": "number"}, "width_um": {"type": "number"},
                       "thickness_um": {"type": "number"}, "jmax_a_per_um2": {"type": "number"},
                       "ivia_max_a": {"type": ["number", "null"]}}}},
    {"name": "cdac_mismatch", "description": "CDAC Pelgrom unit mismatch and MSB DNL sigma.",
     "inputSchema": {"type": "object", "required": ["n_bits", "unit_area_um2", "pelgrom_ac_pct_um"],
        "properties": {"n_bits": {"type": "integer"}, "unit_area_um2": {"type": "number"},
                       "pelgrom_ac_pct_um": {"type": "number"}}}},
    {"name": "thermal_check", "description": "Junction temperature Tj=Ta+P*theta_JA with optional limit verdict.",
     "inputSchema": {"type": "object", "required": ["power_w", "theta_ja_c_per_w"],
        "properties": {"power_w": {"type": "number"}, "theta_ja_c_per_w": {"type": "number"},
                       "tamb_c": {"type": "number"}, "tj_max_c": {"type": ["number", "null"]}}}}
]
_FUNCS = {"pn_to_jitter": pn_to_jitter, "spur_mask_check": spur_mask_check, "adpll_fom": adpll_fom,
          "adc_fom": adc_fom, "ldo_check": ldo_check, "opamp_check": opamp_check,
          "em_check": em_check, "cdac_mismatch": cdac_mismatch, "thermal_check": thermal_check}

def handle(req):
    """One JSON-RPC request dict -> response dict (None for notifications).

    Malformed requests (non-object, non-object params/arguments) get a
    JSON-RPC error response instead of crashing the stdio loop.
    """
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "invalid request: not an object"}}
    method, rid = req.get("method"), req.get("id")
    if rid is None:
        return None
    def ok(result): return {"jsonrpc": "2.0", "id": rid, "result": result}
    def err(code, msg): return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": msg}}
    if method == "initialize":
        return ok({"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                   "serverInfo": {"name": "analog-checker-mcp", "version": __version__}})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        params = req.get("params") or {}
        if not isinstance(params, dict):
            return err(-32602, "invalid params: expected an object")
        fn = _FUNCS.get(params.get("name"))
        if fn is None:
            return err(-32602, f"unknown tool: {params.get('name')}")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return err(-32602, "invalid arguments: expected an object")
        try:
            out = fn(**arguments)
        except (TypeError, ValueError, OverflowError) as e:
            return ok({"content": [{"type": "text", "text": f"error: {e}"}], "isError": True})
        return ok({"content": [{"type": "text", "text": json.dumps(out)}],
                   "structuredContent": out, "isError": False})
    return err(-32601, f"method not found: {method}")

def main(stdin=None, stdout=None, argv=None):
    if stdin is None and stdout is None:
        prog = os.path.basename(sys.argv[0]) if (argv is None and sys.argv and sys.argv[0]) else "analog-checker-mcp"
        p = argparse.ArgumentParser(
            prog=prog,
            description="Run the analog-checker-mcp JSON-RPC 2.0 stdio MCP server.",
        )
        p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
        p.parse_args(argv)
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            resp = handle(json.loads(line))
        except json.JSONDecodeError as e:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(e)}}
        if resp is not None:
            stdout.write(json.dumps(resp) + "\n"); stdout.flush()
    return 0

if __name__ == "__main__":
    sys.exit(main())
