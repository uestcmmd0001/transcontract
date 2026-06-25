"""Command line entrypoint for the Transcontract translator."""

import argparse

from translator_app.pipeline import run_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Translate DOCX into a bilingual English/Chinese DOCX.")
    parser.add_argument("--input", required=True, help="Input .docx path")
    parser.add_argument("--glossary", required=True, help="Glossary .xlsx path")
    parser.add_argument("--output", required=True, help="Output .docx path")
    parser.add_argument("--provider", default="qwen", choices=["qwen", "openai", "claudecode", "mock"])
    parser.add_argument("--protocol", default=None, help="Provider protocol override")
    parser.add_argument("--runs-dir", default="runs", help="Run artifact root directory")
    parser.add_argument("--resume", default=None, help="Resume an existing run id")
    parser.add_argument("--from-stage", default=None, help="Re-run from a specific stage")
    parser.add_argument("--max-segments", type=int, default=None, help="Limit translated segments for smoke runs")
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    run = run_pipeline(
        input_docx=args.input,
        glossary_xlsx=args.glossary,
        output_docx=args.output,
        provider=args.provider,
        protocol=args.protocol,
        runs_dir=args.runs_dir,
        resume=args.resume,
        from_stage=args.from_stage,
        max_segments=args.max_segments,
    )
    print(f"run_id={run.run_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
