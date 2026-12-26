# IceRoot Testnet Status & Faucet Checker

A small, read-only community tool for the IceRoot public testnet, built on the
official API at `https://api-testnet.iceroot.com/api`. No keys, no signing, no
transactions — it only reads public network state. Python 3 standard library
only, nothing to install.

## Why

New testers keep asking the same questions in Discord: *Is the network up?
How far behind is finality? Who is seated as a validator and what share do
they offer voters? What does a transfer actually cost? Am I still eligible
for the faucet, and how many transfers can my balance pay for?* This tool
answers all of them in one command, and can render a shareable HTML dashboard.

## Usage

```bash
python3 iceroot_tool.py status
python3 iceroot_tool.py validators --top 10
python3 iceroot_tool.py fees
python3 iceroot_tool.py account tice1...your-address...
python3 iceroot_tool.py report --account tice1...   # full JSON snapshot
python3 iceroot_tool.py dashboard --account tice1... --out dashboard.html
```

Sample output is in [`examples/report.json`](examples/report.json) and
[`examples/dashboard.html`](examples/dashboard.html).

## What it shows

- **Network**: height, finalized height, finality lag in blocks, sync state,
  chain ID, protocol/software version, round, validator seats.
- **Validators**: registered vs seated count, software-version spread across
  the seated set (useful during upgrade windows), and the top seated
  validators with vote weight, voter count and reward-share terms.
- **Fees**: live schedule from `/network/fees`, with the transfer fee floor
  computed using the documented formula
  `floor = (addonBytes + ceil(max(len − allowance×signatures, 0)/2)) × minFee`
  (3,462-byte one-recipient transfer ⇒ 0.009875 tROOT at the current rate,
  matching the docs' worked example).
- **Account / faucet checker**: balance, nonce, how many transfers the
  balance can pay for at the fee floor, and the faucet balance rule
  (addresses holding ≥ 500 tROOT are ineligible; allowance is up to
  100 tROOT per Discord user per month, resetting 00:00 UTC on the 1st —
  the per-user allowance itself cannot be checked from an address alone).

## Tests

```bash
python3 -m pytest tests -q   # or run the test functions directly
```

Tests pin the fee-floor calculation to the documentation's worked example and
the validator-register surcharge to 250 ROOT.

## Notes

Community tool, not affiliated with Mono Labs. tROOT has no value; testnet
balances do not carry over to mainnet. Official docs: https://docs.iceroot.com
