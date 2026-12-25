"""Asks the LLM about the layouts and saves every raw answer in results/.

python run_eval.py            show one example prompt per wording, no API calls
python run_eval.py --trial    30 calls: every layout once, with the rule code
python run_eval.py --full     450 calls: 30 layouts x 3 wordings x 5 runs

Add --all-rules to ask about every rule in each question. Those answers go in
their own file.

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

from layouts import LAYOUTS
from prompts import (ALL_RULES_FORMAT, ANSWER_FORMAT, WORDINGS, all_rules_question,
                     question)

HERE = Path(__file__).parent
ANSWERS = HERE / "results" / "answers.jsonl"
ALL_RULES_ANSWERS = HERE / "results" / "answers_all_rules.jsonl"
RUNS = 5
WORKERS = 5  # calls at the same time


def setting(name):
    value = os.getenv(name, "").strip()
    if not value:
        sys.exit(f"{name} is missing: fill it in in .env")
    return value


def answers_file(all_rules):
    return ALL_RULES_ANSWERS if all_rules else ANSWERS


def load_answers(all_rules=False):
    path = answers_file(all_rules)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def key(record):
    return record["model"], record["layout"], record["wording"], record["run"]


def plan(model, wordings, runs, all_rules=False):
    """Every call to make, without the ones already saved."""
    done = {key(record) for record in load_answers(all_rules)}
    build = all_rules_question if all_rules else question
    calls = [{"model": model, "layout": layout["id"], "wording": wording, "run": run,
              "prompt": build(layout, wording)}
             for run in range(1, runs + 1) for wording in wordings for layout in LAYOUTS]
    return [call for call in calls if key(call) not in done]


def ask(client, call, all_rules=False):
    """One separate conversation with no tools."""
    response = client.responses.create(model=call["model"], input=call["prompt"],
                                       text={"format": ALL_RULES_FORMAT if all_rules
                                             else ANSWER_FORMAT})
    return {**call, "answer": response.output_text, "status": response.status,
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens}


def run(client, calls, all_rules=False):
    """Make the calls and save each answer as it arrives. Returns saved and failed counts."""
    path = answers_file(all_rules)
    path.parent.mkdir(exist_ok=True)
    saved = failed = tokens_in = tokens_out = 0
    with path.open("a", encoding="utf-8") as file, ThreadPoolExecutor(WORKERS) as pool:
        jobs = {pool.submit(ask, client, call, all_rules): call for call in calls}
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
    parser.add_argument("--all-rules", action="store_true")
    args = parser.parse_args()
    build = all_rules_question if args.all_rules else question

    if not (args.trial or args.full):
        for wording in WORDINGS:
            print(f"===== Wording {wording} =====\n{build(LAYOUTS[0], wording)}")
        shape = ALL_RULES_FORMAT if args.all_rules else ANSWER_FORMAT
        print(f"===== Answer format =====\n{json.dumps(shape, indent=2)}")
        print("No calls made. Use --trial or --full to ask the LLM.")
        return

    load_dotenv(HERE / ".env")
    model, api_key = setting("LLM_MODEL"), setting("LLM_API_KEY")
    wordings, runs = ((1,), 1) if args.trial else (WORDINGS, RUNS)
    calls = plan(model, wordings, runs, args.all_rules)
    print(f"{len(calls)} calls to {model}")
    if calls:
        from openai import OpenAI
        run(OpenAI(api_key=api_key), calls, args.all_rules)


if __name__ == "__main__":
    main()
