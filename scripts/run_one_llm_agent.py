"""Safe CLI preview; never writes to Kroger cart.

python -m scripts.run_one_llm_agent "Buy milk, eggs, and bread" --location 01400513
"""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
from dotenv import load_dotenv
from agentic.agent import SmartCartAgent


def main():
    load_dotenv()
    p = argparse.ArgumentParser()
    p.add_argument("request", help="Natural-language grocery request (quote it in PowerShell)")
    p.add_argument("--location", default=os.getenv("KROGER_LOCATION_ID", "01400513"))
    p.add_argument("--modality", choices=["PICKUP", "DELIVERY"], default="PICKUP")
    p.add_argument("--output", default="one_llm_preview.json")
    args = p.parse_args()
    run = SmartCartAgent(on_event=print).run(args.request, args.location, args.modality)
    data = asdict(run)
    Path(args.output).write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: data[k] for k in ("status", "subtotal", "budget", "blocks", "reviews")}, indent=2))
    print(f"Saved preview: {args.output}. No cart changes were made.")


if __name__ == "__main__":
    main()
