import time
import json
import sys

from agent.parser import parse_request


def main():
    if len(sys.argv) > 1:
        request = " ".join(sys.argv[1:])
    else:
        request = input("Enter shopping request: ")

    print(f"\nUser request: {request}")
    print("\nRunning LLM...\n")

    start = time.perf_counter()

    try:
        plan = parse_request(request)

        elapsed = time.perf_counter() - start

        print("\nVALIDATED SHOPPING PLAN:")
        print(plan.model_dump_json(indent=4))

        print("\nStatus: PASSED (schema validation)")
        print(f"Execution time: {elapsed:.2f} seconds")

    except Exception as e:
        print(f"\nStatus: FAILED")
        print(f"Error: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()