#!/usr/bin/env python3
"""IceRoot Testnet Status & Faucet Checker.

Read-only tool built on the official public testnet API
(https://api-testnet.iceroot.com/api). No keys, no signing, no writes.

Commands:
  status                 network height / finality / version / seats
  validators [--top N]   seated validators, vote weight, share terms
  fees                   live fee schedule + worked transfer floor
  account <tice1...>     balance, nonce, faucet eligibility, tx runway
  report [--account A]   full JSON snapshot (status+fees+validators+account)
  dashboard [--account A] [--out FILE]   self-contained HTML dashboard
"""
import argparse
import html
import json
import math
import sys
import urllib.request
from datetime import datetime, timezone

API = "https://api-testnet.iceroot.com/api"
NI = {"network_identifier": {"blockchain": "iceroot", "network": "testnet"}}
BASE = 10**18
# Docs (docs.iceroot.com/network/fees-and-rewards): a one-recipient ROOT
# transfer from an account whose key is on record is 3,462 bytes, 1 signature.
TRANSFER_BYTES = 3462
FAUCET_MONTHLY_CAP = 100          # tROOT per user per month
FAUCET_BALANCE_LIMIT = 500        # address holding >=500 tROOT is ineligible


def post(path, body):
    req = urllib.request.Request(
        API + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "iceroot-status-tool/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def root(base_units):
    """base units (int/str) -> ROOT float string, exact to 6dp trimmed."""
    v = int(base_units)
    return f"{v / BASE:,.6f}".rstrip("0").rstrip(".") or "0"


def fee_floor(fees, op="TRANSFER", tx_bytes=TRANSFER_BYTES, signatures=1):
    """floor = (addonBytes + ceil(max(len-allowance*sigs,0)/2)) * minFee"""
    min_fee = int(fees["min_fee"])
    allowance = int(fees["witness_allowance"]["ml-dsa-65"])
    addon = int(fees["add_on_bytes"].get(op, 0))
    size = max(tx_bytes - allowance * signatures, 0)
    return (addon + math.ceil(size / 2)) * min_fee


def get_status():
    return post("/network/status", NI)


def get_fees():
    return post("/network/fees", NI)["fees"]


def get_validators():
    return post("/validator/list", NI)


def get_account(address):
    return post("/account/details", {**NI, "account_identifier": {"address": address}})


def summarize_status(s):
    m = s.get("metadata", {})
    cur = s["current_block_identifier"]["index"]
    fin = m.get("finalized_height")
    return {
        "height": cur, "finalized_height": fin,
        "finality_lag_blocks": (cur - fin) if fin is not None else None,
        "synced": s.get("sync_status", {}).get("synced"),
        "chain_id": m.get("chain_id"), "protocol_version": m.get("protocol_version"),
        "software_version": m.get("software_version"), "release": m.get("release"),
        "round": m.get("round"), "seats": m.get("seats"),
        "block_time_utc": datetime.fromtimestamp(
            s["current_block_timestamp"] / 1000, timezone.utc).isoformat(),
    }


def summarize_validators(v, top=10):
    vals = v.get("validators", [])
    seated = [x for x in vals if x.get("ranking", {}).get("seated")]
    seated.sort(key=lambda x: x["ranking"].get("rank", 9999))
    rows = []
    for x in seated[:top]:
        r, t = x.get("ranking", {}), x.get("terms") or {}
        rows.append({
            "rank": r.get("rank"), "name": x.get("name"), "status": x.get("status"),
            "vote_weight_root": root(r.get("vote_weight", 0)),
            "voters": r.get("voters"),
            "share_percent": (t.get("share_basis_points", 0) / 100) if t else None,
            "software": (x.get("attestation") or {}).get("software_version"),
        })
    versions = {}
    for x in seated:
        ver = (x.get("attestation") or {}).get("software_version", "unknown")
        versions[ver] = versions.get(ver, 0) + 1
    return {"total_registered": v.get("total_count", len(vals)),
            "seated": len(seated), "seated_versions": versions, "top": rows}


def summarize_account(a, fees):
    bal = int(a["balances"][0]["value"]) if a.get("balances") else 0
    floor = fee_floor(fees)
    return {
        "address": a.get("address"), "exists": a.get("exists"),
        "balance_troot": root(bal), "nonce": a.get("nonce"),
        "ever_validator": a.get("ever_validator"),
        "transfer_fee_floor_troot": root(floor),
        "transfers_affordable_at_floor": bal // floor if floor else None,
        "faucet_balance_eligible": bal < FAUCET_BALANCE_LIMIT * BASE,
        "faucet_note": (f"Faucet: up to {FAUCET_MONTHLY_CAP} tROOT/user/month, "
                        f"resets 00:00 UTC on the 1st; addresses holding "
                        f">={FAUCET_BALANCE_LIMIT} tROOT are ineligible. "
                        "Allowance is per Discord user, not per address, so this "
                        "checker can only verify the balance rule."),
    }


def build_report(account=None):
    status, fees, vals = get_status(), get_fees(), get_validators()
    rep = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "api": API,
        "network": summarize_status(status),
        "fees": {
            "min_fee_root_per_unit": root(fees["min_fee"]),
            "witness_allowance_bytes": fees["witness_allowance"]["ml-dsa-65"],
            "burn_minimum_troot": root(fees["burn_minimum"]),
            "transfer_floor_troot": root(fee_floor(fees)),
            "vote_floor_example_troot": root(fee_floor(fees, "VOTE")),
            "validator_register_surcharge_troot": root(
                int(fees["add_on_bytes"]["VALIDATOR_REGISTER"]) * int(fees["min_fee"])),
        },
        "validators": summarize_validators(vals),
    }
    if account:
        rep["account"] = summarize_account(get_account(account), fees)
    return rep


def render_dashboard(rep):
    n, f, v = rep["network"], rep["fees"], rep["validators"]
    rows = "".join(
        f"<tr><td>{r['rank']}</td><td>{html.escape(str(r['name']))}</td>"
        f"<td>{r['vote_weight_root']}</td><td>{r['voters']}</td>"
        f"<td>{r['share_percent'] if r['share_percent'] is not None else '—'}%</td>"
        f"<td>{html.escape(str(r['software']))}</td></tr>" for r in v["top"])
    acct = ""
    if "account" in rep:
        a = rep["account"]
        acct = (f"<h2>Account</h2><p><code>{html.escape(a['address'])}</code><br>"
                f"Balance: <b>{a['balance_troot']} tROOT</b> · Nonce: {a['nonce']} · "
                f"Transfers affordable at fee floor: {a['transfers_affordable_at_floor']} · "
                f"Faucet balance-eligible: {'yes' if a['faucet_balance_eligible'] else 'no'}</p>"
                f"<p class=note>{html.escape(a['faucet_note'])}</p>")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>IceRoot Testnet Status</title><style>
body{{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;background:#0b1220;color:#e6edf3}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #26324a;padding:.4rem;text-align:left}}
.card{{background:#111a2e;border:1px solid #26324a;border-radius:12px;padding:1rem;margin:1rem 0}}
.note{{color:#9fb0c3;font-size:.9em}}code{{word-break:break-all}}</style></head><body>
<h1>IceRoot Public Testnet — Status</h1>
<p class=note>Generated {rep['generated_utc']} from the official API {rep['api']} (read-only).</p>
<div class=card><h2>Network</h2><p>Height <b>{n['height']:,}</b> · Finalized {n['finalized_height']:,} ·
Finality lag {n['finality_lag_blocks']} blocks · Synced: {n['synced']}<br>
Chain {n['chain_id']} · Protocol v{n['protocol_version']} · {html.escape(str(n['release']))} ·
Round {n['round']} · Seats {n['seats']}</p></div>
<div class=card><h2>Fees</h2><p>Transfer fee floor <b>{f['transfer_floor_troot']} tROOT</b> ·
Burn minimum {f['burn_minimum_troot']} tROOT · Validator register surcharge {f['validator_register_surcharge_troot']} tROOT</p></div>
<div class=card><h2>Validators</h2><p>{v['seated']} seated of {v['total_registered']} registered ·
Versions: {html.escape(json.dumps(v['seated_versions']))}</p>
<table><tr><th>#</th><th>Name</th><th>Vote weight (ROOT)</th><th>Voters</th><th>Share</th><th>Version</th></tr>{rows}</table></div>
{acct}
<p class=note>Community tool, not affiliated with Mono Labs. tROOT has no value.</p>
</body></html>"""


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status"); sub.add_parser("fees")
    pv = sub.add_parser("validators"); pv.add_argument("--top", type=int, default=10)
    pa = sub.add_parser("account"); pa.add_argument("address")
    pr = sub.add_parser("report"); pr.add_argument("--account")
    pd = sub.add_parser("dashboard"); pd.add_argument("--account")
    pd.add_argument("--out", default="dashboard.html")
    args = p.parse_args(argv)

    if args.cmd == "status":
        print(json.dumps(summarize_status(get_status()), indent=2))
    elif args.cmd == "fees":
        fees = get_fees()
        print(json.dumps({"min_fee_root_per_unit": root(fees["min_fee"]),
                          "transfer_floor_troot": root(fee_floor(fees)),
                          "burn_minimum_troot": root(fees["burn_minimum"]),
                          "add_on_bytes": fees["add_on_bytes"]}, indent=2))
    elif args.cmd == "validators":
        print(json.dumps(summarize_validators(get_validators(), args.top), indent=2))
    elif args.cmd == "account":
        print(json.dumps(summarize_account(get_account(args.address), get_fees()), indent=2))
    elif args.cmd == "report":
        print(json.dumps(build_report(args.account), indent=2))
    elif args.cmd == "dashboard":
        rep = build_report(args.account)
        with open(args.out, "w") as fh:
            fh.write(render_dashboard(rep))
        print(f"Wrote {args.out} (height {rep['network']['height']:,}, "
              f"{rep['validators']['seated']} seated validators)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
