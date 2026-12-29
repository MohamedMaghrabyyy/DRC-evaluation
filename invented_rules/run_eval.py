"""Asks the LLM about the layouts and saves every raw answer in results/.

python invented_rules/run_eval.py            show one example prompt per wording, no API calls
python invented_rules/run_eval.py --trial    30 calls: every layout once, with the rule code
python invented_rules/run_eval.py --full     450 calls: 30 layouts x 3 wordings x 5 runs

Add --all-rules to ask about every rule in each question, or --other-rules to ask
one at a time about the two rules a layout was not made for (900 calls). Each
test has its own answers file.

Answers that are already saved are not asked for again, so a stopped run can be
continued with the same command.
"""
import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "core"))  # for the shared modules

from layouts import LAYOUTS
from checker import OUTPUTS
from prompts import (ALL_RULES_FORMAT, ANSWER_FORMAT, WORDINGS, all_rules_question,
                     question)

ANSWERS = ROOT / "results" / "test1_one_rule" / "answers.jsonl"
ALL_RULES_ANSWERS = ROOT / "results" / "test2_all_rules" / "answers.jsonl"
OTHER_RULES_ANSWERS = ROOT / "results" / "test2_all_rules" / "answers_other_rules.jsonl"
RUNS = 5
WORKERS = 5  # calls at the same time


def setting(name):
    value = os.getenv(name, "").strip()
    if not value:
        sys.exit(f"{name} is missing: fill it in in .env")
    return value


def answers_file(test):
    """test is "one" (the layout's own rule), "all" or "other"."""
    return {"one": ANSWERS, "all": ALL_RULES_ANSWERS, "other": OTHER_RULES_ANSWERS}[test]


def load_answers(test="one"):
    path = answers_file(test)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def key(record):
    return (record["model"], record["layout"], record.get("rule"), record["wording"],
            record["run"])


def questions(test, wording):
    """The layout, prompt and, for the other-rules test, the rule of every question."""
    if test == "other":
        return [{"layout": layout["id"], "rule": rule,
                 "prompt": question({**layout, "rule": rule}, wording)}
                for layout in LAYOUTS for rule in OUTPUTS if rule != layout["rule"]]
    build = all_rules_question if test == "all" else question
    return [{"layout": layout["id"], "prompt": build(layout, wording)} for layout in LAYOUTS]


def plan(model, wordings, runs, test="one"):
    """Every call to make, without the ones already saved."""
    done = {key(record) for record in load_answers(test)}
    calls = [{"model": model, "wording": wording, "run": run, **item}
             for run in range(1, runs + 1) for wording in wordings
             for item in questions(test, wording)]
    return [call for call in calls if key(call) not in done]


def ask(client, call, test="one"):
    """One separate conversation with no tools."""
    response = client.responses.create(model=call["model"], input=call["prompt"],
                                       text={"format": ALL_RULES_FORMAT if test == "all"
                                             else ANSWER_FORMAT})
    return {**call, "answer": response.output_text, "status": response.status,
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens}


def run(client, calls, test="one"):
    """Make the calls and save each answer as it arrives. Returns saved and failed counts."""
    path = answers_file(test)
    path.parent.mkdir(exist_ok=True)
    saved = failed = tokens_in = tokens_out = 0
    with path.open("a", encoding="utf-8") as file, ThreadPoolExecutor(WORKERS) as pool:
        jobs = {pool.submit(ask, client, call, test): call for call in calls}
        for job in as_completed(jobs):
            call = jobs[job]
            try:
                record = job.result()
            except Exception as error:  # not an answer, so it is not saved or scored
                failed += 1
                print(f"{call['layout']} wording {call['wording']} run {call['run']}: "
                      f"{type(error).__name__}")
                if failed >= 5 and not saved:
                    pool.shutdown(cancel_futures=True)
                    sys.exit("The first calls all failed. Check the key, the credit and the model name.")
                continue
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
            file.flush()
            saved += 1
            tokens_in += record["input_tokens"]
            tokens_out += record["output_tokens"]
    print(f"Saved {saved} answers, {failed} failed. "
          f"Tokens: {tokens_in} in, {tokens_out} out. File: {path}")
    return saved, failed


def main():
    parser = argparse.ArgumentParser()
    size = parser.add_mutually_exclusive_group()
    size.add_argument("--trial", action="store_true")
    size.add_argument("--full", action="store_true")
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--all-rules", dest="test", action="store_const", const="all", default="one")
    kind.add_argument("--other-rules", dest="test", action="store_const", const="other")
    args = parser.parse_args()

    if not (args.trial or args.full):
        for wording in WORDINGS:
            print(f"===== Wording {wording} =====\n{questions(args.test, wording)[0]['prompt']}")
        shape = ALL_RULES_FORMAT if args.test == "all" else ANSWER_FORMAT
        print(f"===== Answer format =====\n{json.dumps(shape, indent=2)}")
        print("No calls made. Use --trial or --full to ask the LLM.")
        return

    load_dotenv(ROOT / ".env")
    model, api_key = setting("LLM_MODEL"), setting("LLM_API_KEY")
    wordings, runs = ((1,), 1) if args.trial else (WORDINGS, RUNS)
    calls = plan(model, wordings, runs, args.test)
    print(f"{len(calls)} calls to {model}")
    if calls:
        from openai import OpenAI
        run(OpenAI(api_key=api_key), calls, args.test)


if __name__ == "__main__":
    main()
